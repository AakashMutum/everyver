import json

from everyver import output
from everyver.result import NO_INSTALL, TIMED_OUT, Result, make_result
from everyver.search import changes, group


def ok(text, version="9.9.9"):
    return make_result(version, "/tmp/x", 0, text, "")


def bad(error, text="", code=1):
    return make_result("9.9.9", "/tmp/x", code, text, error)


def report(*results, **kw):
    results = dict(enumerate(results))
    groups = group(results)
    versions = [f"1.{i}.0" for i in results]
    return {
        "package": "p",
        "runtime": "python 3.11",
        "exact_runtime": "python 3.11.9",
        "versions": versions,
        "ran": len(results),
        "results": results,
        "groups": groups,
        "script": "print(1)\n",
        "language": "python",
        "deps": [],
        "changes": [
            {"before": versions[a], "after": versions[b], "adjacent": b - a == 1, "link": None}
            for a, b in changes(groups)
        ],
        **kw,
    }


def test_text():
    r = report(ok("True"), ok("True"), bad("ValueError: x"))
    r["changes"][0]["link"] = "https://l"
    assert list(output.text(r)) == [
        "p  1.0.0 to 1.2.0   python 3.11   ran 3 of 3 releases",
        "",
        "  1.0.0 .. 1.1.0   True",
        "  1.2.0            ValueError: x",
        "",
        "  changed in 1.2.0   https://l",
    ]


def test_a_gap_is_not_called_a_change_in_one_release():
    lines = list(output.text(report(ok("a"), Result(NO_INSTALL), ok("b"))))
    assert lines[3].endswith("couldn't install")
    assert "changed between 1.0.0 and 1.2.0" in lines[-1]
    assert list(output.text(report(ok("a"), ok("a"))))[-1].strip().startswith("no change")


def test_labels_show_what_differs():
    labels = output.labels(group({0: ok("same\nold\n"), 1: ok("same\nnew\n")}))
    assert labels == ["old  (1 of 2 lines)", "new  (1 of 2 lines)"]
    back = output.labels(group({0: ok("top\nold\n"), 1: ok("top\nnew\n"), 2: ok("top\nold\nend\n"), 3: bad("E")}))
    assert back[:2] == ["old  (1 of 2 lines)", "new  (1 of 2 lines)"]
    labels = output.labels(group({0: bad("E", code=2), 1: bad("E", "hi", code=2)}))
    assert labels[0] != labels[1]
    assert output.labels(group({0: Result(TIMED_OUT), 1: ok("")})) == ["timed out", "(no output)"]
    versions = group({0: ok("p 1.0", "1.0"), 1: ok("p 1.1", "1.1")})
    assert output.labels(versions) == ["p <version>"]


def test_control_characters_stay_out_of_the_terminal():
    assert output.tidy("\x1b[31mred\x1b[0m\x07 é") == "red  é"


def test_markdown():
    r = report(ok("a|b"), ok("`c`"), script="x = '```'\n", deps=["numpy<2"])
    lines = list(output.markdown(r))
    assert lines[:3] == ["````python", "x = '```'", "````"]
    assert "| 1.0.0 | `a\\|b` |" in lines
    assert "| 1.1.0 | `` `c` `` |" in lines
    assert "python 3.11.9" in lines[-1]
    assert "numpy<2" in lines[-1]


def test_json():
    data = json.loads(output.as_json(report(ok("a"), Result(NO_INSTALL, error="why"))))
    assert data["ran"] == 2
    assert data["results"][1]["kind"] == NO_INSTALL
    assert data["results"][1]["exit_code"] is None
    assert data["results"][1]["error"] == "why"
