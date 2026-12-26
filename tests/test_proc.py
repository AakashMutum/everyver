import os
import sys
import threading
import time

import pytest

from everyver.proc import Processes, Stopped, remove

# parent starts a child that keeps touching a file, so a survivor is easy to spot
CHILD = "import sys,time\nwhile 1:\n open(sys.argv[1],'a').write('x'); time.sleep(.05)"
PARENT = (
    "import subprocess,sys,time\n"
    "subprocess.Popen([sys.executable,'-c',sys.argv[1],sys.argv[2]])\n"
    "time.sleep(float(sys.argv[3]))"
)


def tree(path, seconds):
    return [sys.executable, "-c", PARENT, CHILD, str(path), str(seconds)]


def assert_quiet(path):
    time.sleep(0.3)
    size = path.stat().st_size
    time.sleep(0.5)
    assert path.stat().st_size == size


def test_output_and_code():
    code = "import sys; print('hi'); print('no', file=sys.stderr); sys.exit(3)"
    done = Processes().run([sys.executable, "-c", code], None, 30)
    assert (done.code, done.stdout.strip(), done.stderr.strip()) == (3, "hi", "no")
    assert not done.timed_out


def test_timeout_kills_the_children(tmp_path):
    log = tmp_path / "log"
    assert Processes().run(tree(log, 60), None, 2).timed_out
    assert_quiet(log)


def test_leftover_children_die_with_the_script(tmp_path):
    log = tmp_path / "log"
    done = Processes().run(tree(log, 1), None, 30)
    assert not done.timed_out
    assert_quiet(log)


def test_stop_kills_everything(tmp_path):
    log = tmp_path / "log"
    procs = Processes()
    threading.Timer(1.5, procs.stop).start()
    with pytest.raises(Stopped):
        procs.run(tree(log, 60), None, 60)
    assert_quiet(log)
    with pytest.raises(Stopped):
        procs.run([sys.executable, "-c", ""], None, 5)


def test_remove_read_only_and_deep(tmp_path):
    top = tmp_path / "top"
    deep = top
    for _ in range(12):
        deep = deep / ("d" * 30)
    prefix = "\\\\?\\" if os.name == "nt" else ""
    os.makedirs(prefix + str(deep))
    file = prefix + str(deep / "f")
    open(file, "w").close()
    os.chmod(file, 0o400)
    remove(str(top))
    assert not top.exists()
