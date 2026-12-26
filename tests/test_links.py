from everyver.links import compare_link, find_repo

REPO = "https://github.com/a/b"


def link(tags, names=("pkg",), before="1.2.3", after="1.3.0"):
    return compare_link(REPO, set(tags), names, before, after)


def test_each_tag_style():
    for style in ("v", "", "pkg@", "pkg-v", "pkg-"):
        expected = f"{REPO}/compare/{style}1.2.3...{style}1.3.0".replace("@", "%40")
        assert link([style + "1.2.3", style + "1.3.0"]) == expected


def test_no_link_unless_both_tags_exist():
    assert link([]) is None
    assert link(["v1.2.3"]) is None
    assert link(["v1.2.3", "v1.3.0-rc.1", "xv1.3.0", "other@1.3.0"]) is None


def test_stray_tag_from_another_package():
    # v1.3.0 belongs to something else in the monorepo
    assert link(["pkg@1.2.3", "v1.3.0"]) is None
    both = ["v1.2.3", "v1.3.0", "pkg@1.2.3", "pkg@1.3.0"]
    assert link(both) == f"{REPO}/compare/pkg%401.2.3...pkg%401.3.0"


def test_scoped_name():
    tags = ["@s/pkg@1.2.3", "@s/pkg@1.3.0"]
    assert link(tags, ["@s/pkg", "pkg"]) == f"{REPO}/compare/%40s/pkg%401.2.3...%40s/pkg%401.3.0"


def test_find_repo():
    assert find_repo(["git+https://github.com/a/b.git"]) == REPO
    assert find_repo(["git@github.com:a/b.git"]) == REPO
    assert find_repo(["github:a/b"]) == REPO
    assert find_repo(["https://github.com/sponsors/a", "https://github.com/a/b/issues"]) == REPO
    assert find_repo(["https://gitlab.com/a/b", "", "https://example.com"]) is None
