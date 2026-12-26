import os

import pytest

from everyver.result import NO_INSTALL, TIMED_OUT, Result, make_result
from everyver.search import MOST, changes, group, samples, search

FOLDER = r"C:\Temp\ev\3" if os.name == "nt" else "/tmp/ev/3"


def out(text, version="9.9.9", code=0, error=""):
    return make_result(version, FOLDER, code, text, error)


def fake(answers):
    ran = []

    def run(indexes):
        assert not set(indexes) & set(ran), "ran a release twice"
        ran.extend(indexes)
        return {i: answers[i] for i in indexes}

    return run, ran


def find(answers, every=False):
    count = len(answers)
    run, ran = fake(answers)
    groups = group(search(range(count) if every else samples([0] * count), run))
    return changes(groups), ran, groups


@pytest.mark.parametrize("at", [1, 2, 37, 98, 99])
def test_one_change_anywhere(at):
    found, ran, _ = find([out("a")] * at + [out("b")] * (100 - at))
    assert found == [(at - 1, at)]
    assert len(ran) < 15


def test_two_changes():
    found, _, groups = find([out("a")] * 30 + [out("b")] * 40 + [out("a")] * 30)
    assert found == [(29, 30), (69, 70)]
    assert [(g.first, g.last) for g in groups] == [(0, 29), (30, 69), (70, 99)]


def test_no_change_runs_only_the_samples():
    found, ran, _ = find([out("a")] * 100)
    assert found == []
    assert len(ran) == 9
    assert {0, 99} <= set(ran)


@pytest.mark.parametrize("count", [1, 2, 9, 10])
def test_few_releases(count):
    found, ran, _ = find([out("a")] * (count - 1) + [out("b")])
    assert found == ([(count - 2, count - 1)] if count > 1 else [])
    assert len(ran) <= count


def test_all_catches_a_blip():
    answers = [out("a")] * 100
    answers[5] = out("b")
    assert find(answers)[0] == []
    assert find(answers, every=True)[0] == [(4, 5), (5, 6)]


def test_starts_at_every_minor():
    minors = [i // 7 for i in range(140)]
    assert samples(minors) == [*range(0, 140, 7), 139]


def test_many_minors_are_thinned_out():
    picked = samples(list(range(500)))
    assert len(picked) <= MOST
    assert {0, 499} <= set(picked)


def test_uninstallable_releases_are_stepped_over():
    broken = Result(NO_INSTALL)
    assert find([out("a")] * 3 + [broken] * 2 + [out("b")] * 3)[0] == [(2, 5)]
    assert find([out("a")] * 3 + [broken] * 2 + [out("a")] * 3)[0] == []
    assert find([broken] * 3 + [out("a")] * 3)[0] == []


def test_kinds_never_mix():
    kinds = [Result(NO_INSTALL), Result(TIMED_OUT), out("", code=1), out("")]
    for i, a in enumerate(kinds):
        for j, b in enumerate(kinds):
            assert a.same(b) == (i == j)


def test_noise_is_ignored():
    other = FOLDER[:-1] + "4"
    a = make_result("1.0", FOLDER, 0, f"<x at 0x7F01> {FOLDER} {FOLDER!r}\r\n", "")
    b = make_result("1.1", other, 0, f"<x at 0x9a2b> {other} {other!r}\n", "")
    assert a.same(b)
    assert "ev" not in a.stdout


def test_home_folder_is_hidden():
    home = os.path.expanduser("~")
    shown = out(f"{home}{os.sep}a {home!r} {home}extra").stdout
    assert shown.startswith(f"~{os.sep}a '~' ")
    assert shown.endswith(f"{home}extra")


def test_release_number_is_ignored():
    assert out("pkg 1.5.0", "1.5.0").same(out("pkg 1.5.1", "1.5.1"))
    assert out("v1.5.0", "1.5.0").same(out("v1.5.1", "1.5.1"))
    assert not out("pkg 11.5.0", "1.5.0").same(out("pkg 11.5.1", "1.5.1"))
    assert not out("1.5.0.1", "1.5.0").same(out("1.5.1.1", "1.5.1"))


def test_constant_that_equals_a_release_number():
    answers = [out("2.0", v) for v in ("1.0", "2.0", "3.0")]
    assert find(answers)[0] == []


def test_stderr_only_counts_on_failure():
    assert out("a", error="warning 1").same(out("a", error="warning 2"))
    assert not out("a", code=1, error="x").same(out("a", code=1, error="y"))
    assert not out("a", code=1).same(out("a", code=2))
