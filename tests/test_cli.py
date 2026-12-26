import json
import os
import subprocess
import sys

import pytest

from everyver.cli import main, parse_args

HERE = os.path.dirname(__file__)


@pytest.mark.parametrize(
    "argv",
    [
        ["p"],
        ["p", "x.py", "-c", "1"],
        ["p", "nope.py"],
        ["p", "x.txt"],
        ["p", "-c", "1", "--npm", "--python", "3.11"],
        ["p", "-c", "1", "--allow-scripts"],
        ["p", "-c", "1", "-j", "0"],
        ["p", "-c", "1", "--md", "--json"],
    ],
)
def test_bad_arguments(argv, capsys):
    with pytest.raises(SystemExit) as stop:
        parse_args(argv)
    assert stop.value.code == 2


@pytest.mark.parametrize(
    ("argv", "said"),
    [
        (["a b", "-c", "1"], "package name"),
        (["a&calc", "--npm", "-c", "1"], "package name"),
        (["p", "-c", "1", "--with", "--index-url=x"], "requirement"),
        (["p", "-c", "1", "--python", "3.11 --x"], "--python"),
    ],
)
def test_bad_names_never_reach_a_command(argv, said, capsys):
    # --with needs the = form for a value that starts with a dash
    if "--with" in argv:
        i = argv.index("--with")
        argv = [*argv[:i], "=".join(argv[i : i + 2])]
    assert main(argv) == 1
    assert said in capsys.readouterr().err


@pytest.mark.parametrize(("mode", "code"), [("stable", 0), ("unstable", 1), ("ctrl+c", 130)])
def test_whole_run_leaves_nothing_behind(tmp_path, mode, code):
    temp = tmp_path / "temp"
    temp.mkdir()
    env = {**os.environ, "TEMP": str(temp), "TMP": str(temp), "TMPDIR": str(temp)}
    env["PYTHONPATH"] = os.path.join(HERE, "..", "src")
    # its own console, so the ctrl+c can't reach pytest
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    done = subprocess.run(
        [sys.executable, os.path.join(HERE, "fake_run.py"), mode],
        env=env, capture_output=True, text=True, timeout=30, creationflags=flags,
        start_new_session=os.name != "nt", check=False,
    )
    assert done.returncode == code, done.stderr
    assert os.listdir(temp) == []
    if mode == "stable":
        assert "1.3.0 .. 1.9.0   new" in done.stdout
        assert "changed in 1.3.0" in done.stdout
    if mode == "unstable":
        assert "isn't stable" in done.stderr


@pytest.mark.live
def test_live_pypi(capsys):
    code = "import iniconfig; print(hasattr(iniconfig, '__version__'), iniconfig.__file__)"
    assert main(["iniconfig", "-c", code, "--since", "2.0.0", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["package"] == "iniconfig"
    assert {r["kind"] for r in data["results"]} == {"ran"}
    assert "<env>" in data["results"][-1]["stdout"]


@pytest.mark.live
def test_live_npm(tmp_path, capsys):
    script = tmp_path / "repro.mjs"
    script.write_text("import n from 'is-number'\nconsole.log(n(' '))\n")
    assert main(["is-number", str(script), "--since", "2", "--until", "3.0.0"]) == 0
    out = capsys.readouterr().out
    assert "changed in 3.0.0" in out
    assert "compare/2.1.0...3.0.0" in out
