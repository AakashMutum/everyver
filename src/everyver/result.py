import os
import re
from dataclasses import dataclass
from urllib.parse import quote

RAN, NO_INSTALL, TIMED_OUT = "ran", "couldn't install", "timed out"


@dataclass(frozen=True)
class Result:
    kind: str
    code: int = 0
    stdout: str = ""
    error: str = ""
    # same output with the release number swapped for <version>
    plain_stdout: str = ""
    plain_error: str = ""

    def same(self, other):
        if self.kind != other.kind:
            return False
        if self.kind != RAN:
            return True
        # Either match counts. A script that prints 2.0 everywhere must not look
        # different on release 2.0, where that text also gets swapped.
        return self.code == other.code and (
            (self.stdout, self.error) == (other.stdout, other.error)
            or (self.plain_stdout, self.plain_error) == (other.plain_stdout, other.plain_error)
        )


def clean(text, folder):
    text = hide_path(text.replace("\r\n", "\n"), folder, "<env>")
    # The output gets pasted into public issues, and home has the user's name.
    home = os.path.expanduser("~")
    if len(home) > 3:
        text = hide_path(text, home, "~")
    return re.sub(r"\b0x[0-9a-fA-F]+", "0x...", text)


def hide_path(text, folder, name):
    slashed = folder.replace("\\", "/")
    # repr() doubles backslashes, node prints file:// urls
    for path in {folder, folder.replace("\\", "\\\\"), slashed, quote(slashed, safe="/:")}:
        flags = re.IGNORECASE if os.name == "nt" else 0
        text = re.sub(re.escape(path) + r"(?![\w-])", lambda _: name, text, flags=flags)
    return text


def hide_version(text, version):
    return re.sub(rf"(?<![\d.]){re.escape(version)}(?!\w|\.\d)", "<version>", text)


def make_result(version, folder, code, stdout, error):
    stdout, error = clean(stdout, folder), clean(error, folder) if code else ""
    return Result(
        RAN, code, stdout, error, hide_version(stdout, version), hide_version(error, version)
    )
