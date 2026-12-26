from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from . import __version__


class Problem(Exception):
    """Something to tell the user in one line."""


@dataclass(frozen=True)
class Release:
    version: str
    key: Any  # sorts in version order
    uploaded: str | None
    prerelease: bool
    files: tuple = ()

    def day_after(self):
        if not self.uploaded:
            return None
        stamp = datetime.strptime(self.uploaded[:19], "%Y-%m-%dT%H:%M:%S")
        return (stamp + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")


def fetch(url, missing):
    request = urllib.request.Request(url, headers={"User-Agent": f"everyver/{__version__}"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        raise Problem(missing if error.code == 404 else f"{url} said {error}") from None
    except OSError as error:
        raise Problem(f"couldn't reach {url}: {getattr(error, 'reason', error)}") from None


def in_range(releases, since, until, pre):
    picked = [
        r
        for r in releases
        if (pre or not r.prerelease)
        and (since is None or r.key >= since)
        and (until is None or r.key <= until)
    ]
    if not picked:
        hint = "" if pre or not any(r.prerelease for r in releases) else " (--pre adds prereleases)"
        raise Problem("no releases in that range" + hint)
    return sorted(picked, key=lambda r: r.key)
