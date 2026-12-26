import json
import os
import re
import shutil

from packaging.requirements import InvalidRequirement, Requirement
from packaging.specifiers import InvalidSpecifier, SpecifierSet
from packaging.tags import compatible_tags, cpython_tags, platform_tags
from packaging.utils import InvalidWheelFilename, canonicalize_name, parse_wheel_filename
from packaging.version import InvalidVersion, Version

from .registry import Problem, Release, fetch

NAME = re.compile(r"[A-Za-z0-9]([A-Za-z0-9._-]*[A-Za-z0-9])?")
INSTALL_TIMEOUT = 600
SCRIPTS = ("Scripts", "python.exe") if os.name == "nt" else ("bin", "python")


def parse_version(text):
    try:
        return Version(text)
    except InvalidVersion:
        raise Problem(f"{text} isn't a version") from None


def releases_from(data):
    releases = []
    for text, files in data["releases"].items():
        files = [f for f in files if not f["yanked"]]
        try:
            version = Version(text)
        except InvalidVersion:
            continue
        if files:
            uploaded = max(f["upload_time_iso_8601"] for f in files)
            releases.append(Release(text, version, uploaded, version.is_prerelease, tuple(files)))
    return releases


def has_wheel(release):
    return any(f["packagetype"] == "bdist_wheel" for f in release.files)


def installs_on(release, python, tags):
    for file in release.files:
        try:
            if file["requires_python"] and python not in SpecifierSet(file["requires_python"]):
                continue
        except InvalidSpecifier:
            pass
        if file["packagetype"] == "bdist_wheel":
            try:
                if not tags.isdisjoint(parse_wheel_filename(file["filename"])[3]):
                    return True
            except InvalidWheelFilename:
                continue
        elif file["packagetype"] == "sdist" and not has_wheel(release):
            return True
    return False


def build_tools_floor(python):
    """uv can't build anything with a setuptools from before 40.8 (early 2019).

    A bit later than that still has what old setup.py files use. Python 3.12
    and up need one that brings its own distutils.
    """
    return "2020-01-01T00:00:00Z" if Version(python) < Version("3.12") else "2023-12-01T00:00:00Z"


def pick_python(releases, pythons, platforms=None):
    """The minor that installs the newest release and the most others.

    The oldest on a tie. Each new python drops things old releases import, like
    distutils, and that would look like a change in the package.
    """
    platforms = list(platforms or platform_tags())
    best = None
    for python in sorted(pythons):
        minor = python.release[:2]
        short = f"cp{minor[0]}{minor[1]}"
        tags = {*cpython_tags(minor, [short], platforms), *compatible_tags(minor, short, platforms)}
        works = [installs_on(r, python, tags) for r in releases]
        count = works[-1], sum(works)
        if best is None or count > best[0]:
            best = count, "{}.{}".format(*minor)
    return best[1]


class PyPI:
    def __init__(self, name, options, processes):
        if not NAME.fullmatch(name):
            raise Problem(f"{name} isn't a PyPI package name")
        for dep in options.deps:
            try:
                Requirement(dep)
            except InvalidRequirement:
                raise Problem(f"--with {dep} isn't a requirement") from None
        if options.python and not re.fullmatch(r"3\.\d+", options.python):
            raise Problem("--python wants a version like 3.11")
        self.uv = shutil.which("uv")
        if not self.uv:
            raise Problem("this needs uv: https://docs.astral.sh/uv/getting-started/installation/")
        self.options = options
        self.processes = processes
        self.python = options.python
        self.exact = None
        data = fetch(f"https://pypi.org/pypi/{name}/json", f"no package called {name} on PyPI")
        self.name = data["info"]["name"]
        self.tag_names = [self.name, canonicalize_name(self.name)]
        self.all_releases = releases_from(data)
        urls = data["info"]["project_urls"] or {}
        words = ("source", "repository", "code", "github")
        source_first = sorted(urls, key=lambda k: not any(w in k.lower() for w in words))
        self.urls = [*(urls[k] for k in source_first), data["info"]["home_page"] or ""]

    parse_version = staticmethod(parse_version)

    @staticmethod
    def minor(key):
        return key.release[:2]

    @property
    def runtime(self):
        return f"python {self.python}"

    @property
    def exact_runtime(self):
        return f"python {self.exact or self.python}"

    def prepare(self, releases, folder):
        if self.python:
            return
        # uv's own builds only. Python from the Microsoft Store starts outside
        # the job object, so a timeout couldn't kill it.
        listed = self.processes.run(
            [self.uv, "python", "list", "--managed-python", "--output-format", "json"], folder, 60
        )
        if listed.code:
            raise Problem(f"uv python list failed: {listed.stderr.strip()}")
        newest = {}
        for item in json.loads(listed.stdout):
            version = Version(item["version"])
            if (
                item["implementation"] == "cpython"
                and item["variant"] == "default"
                and not version.is_prerelease
                and version >= Version("3.8")
            ):
                minor = version.release[:2]
                newest[minor] = max(version, newest.get(minor, version))
        if not newest:
            raise Problem("uv has no python it can use here")
        self.python = pick_python(releases, newest.values())

    def install(self, release, folder):
        made = self.processes.run(
            [self.uv, "venv", "--managed-python", "--no-project", "--python", self.python, folder],
            folder,
            INSTALL_TIMEOUT,
        )
        if made.code:
            raise Problem(f"uv couldn't set up python {self.python}: {made.stderr.strip()}")
        with open(os.path.join(folder, "pyvenv.cfg"), encoding="utf-8") as file:
            self.exact = re.search(r"version_info = (\S+)", file.read())[1]
        args = [self.uv, "pip", "install", "--python", os.path.join(folder, *SCRIPTS)]
        if has_wheel(release):
            args += ["--only-binary", self.name]
        if not self.options.latest_deps:
            day = release.day_after()
            args += ["--exclude-newer", day]
            build_day = max(day, build_tools_floor(self.python))
            for tool in ("setuptools", "wheel"):
                args += ["--exclude-newer-package", f"{tool}={build_day}"]
        args += [f"{self.name}=={release.version}", *self.options.deps]
        return self.processes.run(args, folder, INSTALL_TIMEOUT)

    def command(self, script, folder):
        return [os.path.join(folder, *SCRIPTS), script]

    def snippet_name(self, code):
        # Not `code.py` or similar: this folder goes first on sys.path.
        return "everyver_snippet.py"

    def place(self, script, folder):
        return script

    @staticmethod
    def error_line(stderr):
        lines = [line.strip() for line in stderr.splitlines() if line.strip()]
        return lines[-1] if lines else ""
