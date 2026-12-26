import argparse
import os
import signal
import sys
import tempfile
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

from . import __version__, output
from .links import compare_link, find_repo, read_tags
from .npm import Npm
from .proc import Processes, remove
from .pypi import PyPI
from .registry import Problem, in_range
from .result import NO_INSTALL, TIMED_OUT, Result, clean, make_result
from .search import changes, group, samples, search

ECOSYSTEMS = {".py": PyPI, ".js": Npm, ".mjs": Npm, ".cjs": Npm}


def parse_args(argv):
    parser = argparse.ArgumentParser(
        prog="everyver",
        description="Run one script against every release of a PyPI or npm package "
        "and see where the output changed.",
    )
    add = parser.add_argument
    add("package")
    add("script", nargs="?", help=".py runs against PyPI, .js .mjs .cjs against npm")
    add("-c", dest="code", help="run this code instead of a file")
    add("--npm", action="store_true", help="with -c: the package is on npm")
    add("--since", metavar="V", help="oldest release to look at")
    add("--until", metavar="V", help="newest release to look at")
    add("--pre", action="store_true", help="include prereleases")
    add("--python", metavar="X.Y", help="python to use, picked from the wheels otherwise")
    add("--with", dest="deps", action="append", default=[], metavar="DEP",
        help="extra package the script needs, can be repeated")
    add("--all", action="store_true", help="run every release instead of searching")
    add("-j", dest="jobs", type=int, default=4, metavar="N", help="releases at once (default 4)")
    add("--timeout", type=float, default=60, metavar="SEC", help="per run (default 60)")
    add("--latest-deps", action="store_true",
        help="use today's dependencies, not the ones from when each release came out")
    add("--allow-scripts", action="store_true", help="let npm packages run install scripts")
    shape = parser.add_mutually_exclusive_group()
    shape.add_argument("--md", action="store_true", help="print a block for a GitHub issue")
    shape.add_argument("--json", action="store_true", help="print everything as JSON")
    add("--version", action="version", version=__version__)
    args = parser.parse_args(argv)

    if (args.script is None) == (args.code is None):
        parser.error("give a script or -c CODE, one of the two")
    if args.jobs < 1 or args.timeout <= 0:
        parser.error("-j and --timeout have to be above zero")
    if args.script is None:
        args.ecosystem = Npm if args.npm else PyPI
    else:
        args.ecosystem = ECOSYSTEMS.get(os.path.splitext(args.script)[1].lower())
        if not args.ecosystem:
            parser.error("the script has to end in .py, .js, .mjs or .cjs")
        if args.npm and args.ecosystem is PyPI:
            parser.error("--npm doesn't go with a .py script")
        if not os.path.isfile(args.script):
            parser.error(f"can't find {args.script}")
        args.script = os.path.abspath(args.script)
    if args.ecosystem is Npm and args.python:
        parser.error("--python is only for PyPI packages")
    if args.ecosystem is PyPI and args.allow_scripts:
        parser.error("--allow-scripts is only for npm packages")
    return args


class App:
    def __init__(self, args, root, processes):
        self.args, self.root, self.processes = args, root, processes
        self.packages = args.ecosystem(args.package, args, processes)
        self.env = {
            k: v
            for k, v in os.environ.items()
            if k not in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV", "NODE_PATH")
        }
        self.env["PYTHONIOENCODING"] = "utf-8"

    def run_one(self, release):
        folder = tempfile.mkdtemp(dir=self.root)
        try:
            done = self.packages.install(release, folder)
            if done.code or done.timed_out:
                return Result(NO_INSTALL, error=clean(done.stderr.strip(), folder))
            script = self.args.script
            if script is None:
                script = os.path.join(folder, self.packages.snippet_name(self.args.code))
                with open(script, "w", encoding="utf-8") as file:
                    file.write(self.args.code + "\n")
            else:
                script = self.packages.place(script, folder)
            command = self.packages.command(script, folder)
            done = self.processes.run(command, None, self.args.timeout, self.env)
            if done.timed_out:
                return Result(TIMED_OUT)
            error = self.packages.error_line(done.stderr)
            return make_result(release.version, folder, done.code, done.stdout, error)
        finally:
            remove(folder)

    def run_many(self, releases):
        pool = ThreadPoolExecutor(self.args.jobs)
        try:
            futures = [pool.submit(self.run_one, r) for r in releases]
            left = set(futures)
            while left:
                # Windows can't deliver ctrl+c during a wait with no timeout
                done, left = wait(left, 0.2, FIRST_COMPLETED)
                for future in done:
                    future.result()
            return [f.result() for f in futures]
        except BaseException:
            self.processes.stop()
            raise
        finally:
            pool.shutdown(cancel_futures=True)

    def report(self):
        args, packages = self.args, self.packages
        since, until = (v and packages.parse_version(v) for v in (args.since, args.until))
        releases = in_range(packages.all_releases, since, until, args.pre)
        packages.prepare(releases, self.root)
        newest = len(releases) - 1

        self.say(f"running {releases[newest].version} twice")
        first, second = self.run_many([releases[newest]] * 2)
        if not first.same(second):
            shown = output.labels(group({0: first, 1: second}))
            raise Problem(
                f"the script's output isn't stable, two runs on {releases[newest].version} gave:\n"
                f"  {shown[0]}\n  {shown[1]}"
            )
        known = {newest: first}

        def run(indexes):
            todo = [i for i in indexes if i not in known]
            if todo:
                self.say("running " + ", ".join(releases[i].version for i in todo))
                known.update(zip(todo, self.run_many([releases[i] for i in todo])))
            return {i: known[i] for i in indexes}

        start = range(len(releases))
        if not args.all:
            start = samples([packages.minor(r.key) for r in releases])
        results = search(start, run)
        groups = group(results)
        found = changes(groups)
        repo = find_repo(packages.urls) if found else None
        tags = read_tags(repo, self.processes, self.root) if repo else set()
        self.say("")
        if args.script:
            with open(args.script, encoding="utf-8", errors="replace") as file:
                code = file.read()
        return {
            "package": packages.name,
            "runtime": packages.runtime,
            "exact_runtime": packages.exact_runtime,
            "versions": [r.version for r in releases],
            "ran": len(results),
            "results": results,
            "groups": groups,
            "script": code if args.script else args.code,
            "language": "python" if args.ecosystem is PyPI else "js",
            "deps": args.deps,
            "changes": [
                {
                    "before": releases[a].version,
                    "after": releases[b].version,
                    "adjacent": b - a == 1,
                    "link": compare_link(
                        repo, tags, packages.tag_names, releases[a].version, releases[b].version
                    ),
                }
                for a, b in found
            ],
        }

    def say(self, message):
        if sys.stderr.isatty():
            width = os.get_terminal_size(sys.stderr.fileno()).columns - 1
            print("\r" + message[:width].ljust(width) + "\r", end="", file=sys.stderr, flush=True)


def main(argv=None):
    args = parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="backslashreplace")
    # so a killed run also cleans up, instead of leaving installs going
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    # realpath: a short name like RUNNER~1 or a linked /tmp would show up in the
    # script's output in its long form and not get replaced
    root = os.path.realpath(tempfile.mkdtemp(prefix="everyver-"))
    try:
        report = App(args, root, Processes()).report()
        if args.json:
            print(output.as_json(report))
        else:
            for line in (output.markdown if args.md else output.text)(report):
                print(line)
        if output.all_uninstallable(report):
            newest = report["results"][len(report["versions"]) - 1]
            print(f"\nnothing would install. the newest one said:\n{newest.error}", file=sys.stderr)
            return 1
    except Problem as problem:
        print(f"everyver: {problem}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nstopped", file=sys.stderr)
        return 130
    finally:
        remove(root)
    return 0
