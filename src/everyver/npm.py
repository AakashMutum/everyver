import json
import os
import re
import shutil
from urllib.parse import quote

from .registry import Problem, Release, fetch

NAME = re.compile(r"(@[a-z0-9~-][a-z0-9._~-]*/)?[A-Za-z0-9~][A-Za-z0-9._~-]*")
VERSION = re.compile(r"v?(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?")
INSTALL_TIMEOUT = 600


def semver(text):
    match = VERSION.fullmatch(text)
    if not match:
        raise Problem(f"{text} isn't a version")
    *numbers, pre = match.groups()
    # numeric parts sort below words, and any prerelease below the release
    parts = tuple(
        (0, int(p), "") if p.isdigit() else (1, 0, p) for p in (pre.split(".") if pre else ())
    )
    return (*(int(n or 0) for n in numbers), not pre, parts)


def releases_from(data):
    releases = []
    for version in data.get("versions", {}):
        try:
            key = semver(version)
        except Problem:
            continue
        releases.append(Release(version, key, data["time"].get(version), not key[3]))
    return releases


def split_dep(dep):
    name, _, wanted = dep[1:].partition("@")
    name = dep[0] + name
    if not NAME.fullmatch(name):
        raise Problem(f"--with {dep} isn't an npm package")
    return name, wanted or "latest"


class Npm:
    def __init__(self, name, options, processes):
        if not NAME.fullmatch(name):
            raise Problem(f"{name} isn't an npm package name")
        self.deps = dict(split_dep(dep) for dep in options.deps)
        self.node, self.npm = shutil.which("node"), shutil.which("npm")
        if not self.node or not self.npm:
            raise Problem("this needs node and npm: https://nodejs.org/en/download")
        self.options = options
        self.processes = processes
        data = fetch(
            f"https://registry.npmjs.org/{quote(name, safe='@')}", f"no package called {name} on npm"
        )
        self.name = data["name"]
        self.tag_names = [self.name, self.name.split("/")[-1]]
        self.all_releases = releases_from(data)
        repo = data.get("repository") or ""
        self.urls = [repo.get("url", "") if isinstance(repo, dict) else repo]

    parse_version = staticmethod(semver)

    @staticmethod
    def minor(key):
        return key[:2]

    @property
    def exact_runtime(self):
        return self.runtime

    def prepare(self, releases, folder):
        done = self.processes.run([self.node, "--version"], folder, 60)
        self.runtime = "node " + done.stdout.strip().lstrip("v")

    def install(self, release, folder):
        # Names and ranges go in through package.json. npm is a .cmd file on
        # Windows, and cmd would read the ^ and > in a range as its own syntax.
        with open(os.path.join(folder, "package.json"), "w", encoding="utf-8") as file:
            json.dump({"private": True, "dependencies": {**self.deps, self.name: release.version}}, file)
        args = [self.npm, "install", "--no-audit", "--no-fund", "--no-package-lock"]
        if not self.options.allow_scripts:
            args.append("--ignore-scripts")
        if release.uploaded and not self.options.latest_deps:
            args += ["--before", release.day_after()]
        return self.processes.run(args, folder, INSTALL_TIMEOUT)

    def command(self, script, folder):
        return [self.node, script]

    def snippet_name(self, code):
        return "snippet.cjs" if re.search(r"\brequire\s*\(", code) else "snippet.mjs"

    def place(self, script, folder):
        # node looks for packages next to the script, not in the working folder
        return shutil.copy(script, folder)

    @staticmethod
    def error_line(stderr):
        lines = [line.rstrip() for line in stderr.splitlines() if line.strip()]
        # An uncaught error ends with the stack and node's version, which
        # would make every failure look the same.
        if lines and re.match(r"Node\.js v\d", lines[-1]):
            lines.pop()
            stack = next((i for i, x in enumerate(lines) if re.match(r"\s+at ", x)), len(lines))
            lines = lines[:stack]
            # Some messages go on with advice and sample code.
            lines = [x for x in lines if re.match(r"\w*Error\b.*:", x)][:1] or lines
        return lines[-1].strip() if lines else ""
