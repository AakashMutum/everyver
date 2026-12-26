import os
import re
import shutil
from urllib.parse import quote

REPO = re.compile(r"(?:github\.com[/:]|^github:)([\w.-]+)/([\w.-]+)")
NOT_OWNERS = {"sponsors", "orgs", "apps", "marketplace"}


def find_repo(urls):
    for url in urls:
        match = REPO.search(url)
        if match and match[1].lower() not in NOT_OWNERS:
            return f"https://github.com/{match[1]}/{re.sub(r'[.]git$', '', match[2])}"
    return None


def read_tags(repo, processes, folder):
    git = shutil.which("git")
    if not git:
        return set()
    # A missing repo asks for a login, which would hang or open a window.
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}
    done = processes.run(
        [git, "-c", "credential.helper=", "ls-remote", "--tags", repo], folder, 60, env
    )
    return set(re.findall(r"refs/tags/(.+?)(?:\^\{\})?$", done.stdout, re.MULTILINE))


def compare_link(repo, tags, names, before, after):
    # The package's own tags first: in a monorepo a plain v1.2.3 can belong to
    # another package. Both ends have to use the same style.
    styles = [f"{name}{sep}" for name in names for sep in ("@", "-v", "-")] + ["v", ""]
    for style in styles:
        if style + before in tags and style + after in tags:
            old, new = (quote(style + v, safe="/") for v in (before, after))
            return f"{repo}/compare/{old}...{new}"
    return None
