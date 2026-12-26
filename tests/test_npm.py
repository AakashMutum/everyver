import pytest

from everyver.npm import NAME, Npm, releases_from, semver, split_dep
from everyver.registry import Problem, in_range


def test_semver_order():
    order = ["1.0.0-alpha", "1.0.0-alpha.1", "1.0.0-alpha.beta", "1.0.0-beta", "1.0.0-beta.2"]
    order += ["1.0.0-beta.11", "1.0.0-rc.1", "1.0.0", "1.2.0", "1.10.0", "2.0.0"]
    assert sorted(set(order), key=semver) == order
    assert semver("4") == semver("4.0.0") == semver("v4.0.0+build.5")


@pytest.mark.parametrize("bad", ["", "latest", "1.2.3 & calc", "^1.0.0", "1.2.3.4"])
def test_bad_versions(bad):
    with pytest.raises(Problem):
        semver(bad)


def test_prereleases():
    data = {
        "versions": dict.fromkeys(["1.0.0", "1.1.0-rc.1", "junk"]),
        "time": {"1.0.0": "2020-01-01T00:00:00.000Z"},
    }
    releases = releases_from(data)
    assert [r.version for r in in_range(releases, None, None, False)] == ["1.0.0"]
    assert len(in_range(releases, None, None, True)) == 2
    assert releases[0].day_after() == "2020-01-02T00:00:00Z"
    assert releases[1].day_after() is None


def test_names():
    for good in ("hono", "@hono/node-server", "lodash.get", "JSONStream"):
        assert NAME.fullmatch(good)
    for bad in ("", "../x", "a b", "a&calc", "@x", "@a/b/c", "a%PATH%"):
        assert not NAME.fullmatch(bad)


def test_deps():
    assert split_dep("zod") == ("zod", "latest")
    assert split_dep("zod@^3.1.0") == ("zod", "^3.1.0")
    assert split_dep("@types/node@>=20 <22") == ("@types/node", ">=20 <22")


def test_error_line_skips_the_stack():
    thrown = (
        "file:///x/a.mjs:1\nthrow new TypeError('no')\n^\n\nTypeError: no\n"
        "    at file:///x/a.mjs:1:7\n    at b (c.js:2:3) {\n  code: 'E'\n}\n\nNode.js v22.1.0\n"
    )
    assert Npm.error_line(thrown) == "TypeError: no"
    assert Npm.error_line("warn\nplain message\n\n") == "plain message"
    assert Npm.error_line("") == ""


def test_error_line_skips_the_advice():
    thrown = (
        "file:///x/a.mjs:1\nimport { a } from 'p'\n         ^\n"
        "SyntaxError: Named export 'a' not found.\nfor example using:\n\n"
        "import pkg from 'p';\nconst { a } = pkg;\n\n    at x (y.js:1:2)\n\nNode.js v22.1.0\n"
    )
    assert Npm.error_line(thrown) == "SyntaxError: Named export 'a' not found."
