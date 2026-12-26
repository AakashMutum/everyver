import pytest
from packaging.version import Version

from everyver.pypi import build_tools_floor, has_wheel, pick_python, releases_from
from everyver.registry import Problem, in_range

PYTHONS = [Version(v) for v in ("3.8.20", "3.9.25", "3.10.22", "3.11.18", "3.12.16")]
LINUX = ["manylinux_2_17_x86_64", "linux_x86_64"]


def file(name, requires=None, yanked=False, at="2024-01-01T00:00:00.000000Z"):
    kind = "bdist_wheel" if name.endswith(".whl") else "sdist"
    return {
        "filename": name,
        "packagetype": kind,
        "requires_python": requires,
        "yanked": yanked,
        "upload_time_iso_8601": at,
    }


def wheels(version, *minors, requires=None):
    return [
        file(f"p-{version}-cp3{m}-cp3{m}-manylinux_2_17_x86_64.whl", requires) for m in minors
    ]


def pick(releases):
    return pick_python(releases_from({"releases": releases}), PYTHONS, LINUX)


def test_python_with_the_most_wheels_wins():
    assert pick({"1": wheels(1, 8, 9), "2": wheels(2, 9, 10), "3": wheels(3, 10, 11)}) == "3.10"


def test_python_has_to_install_the_newest_release():
    assert pick({"1": wheels(1, 8, 9), "2": wheels(2, 8, 9), "3": wheels(3, 11, 12)}) == "3.11"


def test_python_tie_goes_to_the_oldest():
    assert pick({"1": [file("p-1-py3-none-any.whl")]}) == "3.8"
    assert pick({"1": [file("p-1.tar.gz")]}) == "3.8"


def test_python_respects_requires_python():
    assert pick({"1": [file("p-1-py3-none-any.whl", ">=3.9,<3.11")]}) == "3.9"
    # 3.11.4 and up is fine for a current 3.11
    assert pick({"1": wheels(1, 11, requires=">=3.11.4")}) == "3.11"


def test_python_ignores_other_platforms_and_sdists_next_to_wheels():
    other = [file("p-1-cp312-cp312-win_amd64.whl"), file("p-1.tar.gz"), *wheels(1, 9)]
    assert pick({"1": other}) == "3.9"


def test_abi3_wheels_count_for_newer_pythons():
    abi3 = [file("p-1-cp39-abi3-manylinux_2_17_x86_64.whl")]
    assert pick({"1": abi3, "2": wheels(2, 11, 12)}) == "3.11"
    assert pick({"1": wheels(1, 8, 10), "2": abi3}) == "3.10"


def test_build_tools_are_new_enough_for_the_python():
    assert build_tools_floor("3.8") < build_tools_floor("3.12") == build_tools_floor("3.14")


def test_yanked_and_broken_releases_are_skipped():
    releases = releases_from(
        {
            "releases": {
                "1.0": [file("p-1.0.tar.gz")],
                "1.1": [file("p-1.1.tar.gz", yanked=True)],
                "1.2": [],
                "what": [file("p-what.tar.gz")],
            }
        }
    )
    assert [r.version for r in releases] == ["1.0"]
    assert not has_wheel(releases[0])


def test_range_is_sorted_by_version_not_date():
    names = ["2.0", "1.10", "1.9", "2.1rc1"]
    releases = releases_from({"releases": {v: [file(f"p-{v}.tar.gz")] for v in names}})

    def versions(*args):
        return [r.version for r in in_range(releases, *args)]

    assert versions(None, None, False) == ["1.9", "1.10", "2.0"]
    assert versions(None, None, True) == ["1.9", "1.10", "2.0", "2.1rc1"]
    assert versions(Version("1.10"), Version("2.0"), False) == ["1.10", "2.0"]
    with pytest.raises(Problem, match="--pre"):
        versions(Version("2.1rc1"), None, False)


def test_dependencies_stop_a_day_after_the_last_upload():
    files = [
        file("p-1.tar.gz", at="2024-02-28T10:00:00.123456Z"),
        file("p-1-py3-none-any.whl", at="2024-02-28T12:30:00.654321Z"),
    ]
    assert releases_from({"releases": {"1": files}})[0].day_after() == "2024-02-29T12:30:00Z"
