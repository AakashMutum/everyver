"""Runs the real command line on a made up package, for test_cli.py."""

import os
import signal
import sys
import threading

from everyver import cli
from everyver.proc import Done
from everyver.registry import Release

mode = sys.argv[1]


class Fake:
    name, tag_names, urls = "fake", ["fake"], []
    runtime = exact_runtime = "python"
    all_releases = tuple(Release(f"1.{i}.0", i, None, False) for i in range(10))

    def __init__(self, *_):
        pass

    @staticmethod
    def minor(key):
        return key

    def prepare(self, releases, folder):
        pass

    def install(self, release, folder):
        with open(os.path.join(folder, "answer"), "w") as file:
            file.write("new" if release.key >= 3 else "old")
        return Done(0, "", "", False)

    def snippet_name(self, code):
        return "s.py"

    def command(self, script, folder):
        return [sys.executable, script]

    @staticmethod
    def error_line(stderr):
        return stderr


def interrupt():
    if os.name == "nt":
        import ctypes

        # "ignore ctrl+c" is inherited, and some shells and CI runners set it
        ctypes.windll.kernel32.SetConsoleCtrlHandler(None, False)
        ctypes.windll.kernel32.GenerateConsoleCtrlEvent(0, 0)
    else:
        os.kill(os.getpid(), signal.SIGINT)


code = "import os; print(open(os.path.join(os.path.dirname(__file__), 'answer')).read())"
if mode == "unstable":
    code = "import uuid; print(uuid.uuid4())"
if mode == "ctrl+c":
    code = (
        "import subprocess, sys, time\n"
        "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
        "time.sleep(60)"
    )
    threading.Timer(3, interrupt).start()
cli.PyPI = Fake
sys.exit(cli.main(["fake", "-c", code]))
