import json
import platform
import re

from .result import NO_INSTALL, RAN


def tidy(line):
    line = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", line)
    return "".join(c if c.isprintable() else " " for c in line).strip()


def texts(group):
    """The group's own output, or the <version> form if only that is shared."""
    first = group.results[0]
    if all((r.stdout, r.error) == (first.stdout, first.error) for r in group.results):
        return first.stdout, first.error
    return first.plain_stdout, first.plain_error


def summary(stdout, others):
    """One line for some output: the one that the fewest other groups have too."""
    lines = [line for line in stdout.splitlines() if line.strip()]
    if not lines:
        return "(no output)"
    if len(lines) == 1:
        return tidy(lines[0])
    others = [set(other.splitlines()) for other in others]
    line = min(lines, key=lambda x: sum(x in other for other in others))
    return f"{tidy(line)}  (1 of {len(lines)} lines)"


def labels(groups):
    outputs = [texts(g) for g in groups]
    found = []
    for i, (g, (stdout, error)) in enumerate(zip(groups, outputs)):
        result = g.results[0]
        others = [o[0] for j, o in enumerate(outputs) if j != i and groups[j].results[0].kind == RAN]
        if result.kind != RAN:
            found.append(result.kind)
        elif result.code == 0:
            found.append(summary(stdout, others))
        else:
            # Same error as another group, so the difference is somewhere else.
            twin = any(
                j != i and other.results[0].code and outputs[j][1] == error
                for j, other in enumerate(groups)
            )
            label = tidy(error) or "failed with no error text"
            if twin or not error:
                label += f"  (exit {result.code}, printed: {summary(stdout, others)})"
            found.append(label)
    return found


def table(report):
    rows = []
    for g, label in zip(report["groups"], labels(report["groups"])):
        rows.append((report["versions"][g.first], report["versions"][g.last], label))
    return rows


def change_line(change):
    if change["adjacent"]:
        return f"changed in {change['after']}"
    return f"changed between {change['before']} and {change['after']}, the ones in between won't install"


def no_change(report):
    skipped = len(report["versions"]) - report["ran"]
    more = f", --all runs the other {skipped} too" if skipped else ""
    return f"no change in the releases that ran{more}"


def text(report):
    versions, rows = report["versions"], table(report)
    yield (
        f"{report['package']}  {versions[0]} to {versions[-1]}   {report['runtime']}   "
        f"ran {report['ran']} of {len(versions)} releases"
    )
    yield ""
    left = max(len(r[0]) for r in rows)
    right = max(len(r[1]) for r in rows)
    for first, last, label in rows:
        middle = "    " if first == last else " .. "
        yield f"  {first:<{left}}{middle}{'' if first == last else last:<{right}}   {label}"
    yield ""
    for change in report["changes"]:
        yield f"  {change_line(change)}" + (f"   {change['link']}" if change["link"] else "")
    if not report["changes"]:
        yield f"  {no_change(report)}"


def fence(content):
    ticks = max((len(run) for run in re.findall(r"`+", content)), default=0)
    return "`" * max(3, ticks + 1)


def cell(value):
    ticks = "`" * (max((len(run) for run in re.findall(r"`+", value)), default=0) + 1)
    pad = " " if "`" in value else ""
    return f"{ticks}{pad}{value}{pad}{ticks}".replace("|", "\\|")


def markdown(report):
    marks = fence(report["script"])
    yield f"{marks}{report['language']}"
    yield report["script"].rstrip("\n")
    yield marks
    yield ""
    yield f"| {report['package']} | result |"
    yield "|---|---|"
    for first, last, label in table(report):
        yield f"| {first if first == last else f'{first} to {last}'} | {cell(label)} |"
    yield ""
    for change in report["changes"]:
        yield f"- {change_line(change)}" + (f": {change['link']}" if change["link"] else "")
    if not report["changes"]:
        yield f"- {no_change(report)}"
    yield ""
    extra = f", with {', '.join(cell(d) for d in report['deps'])}" if report["deps"] else ""
    yield (
        f"Ran {report['ran']} of {len(report['versions'])} releases on "
        f"{report['exact_runtime']}, {platform.platform()}{extra}."
    )


def as_json(report):
    versions = report["versions"]
    return json.dumps(
        {
            "package": report["package"],
            "runtime": report["exact_runtime"],
            "os": platform.platform(),
            "releases": len(versions),
            "ran": report["ran"],
            "ranges": [
                {"first": first, "last": last, "result": label}
                for first, last, label in table(report)
            ],
            "changes": [
                {key: change[key] for key in ("before", "after", "link")}
                for change in report["changes"]
            ],
            "results": [
                {
                    "version": versions[i],
                    "kind": r.kind,
                    "exit_code": r.code if r.kind == RAN else None,
                    "stdout": r.stdout,
                    "error": r.error,
                }
                for i, r in sorted(report["results"].items())
            ],
        },
        indent=2,
    )


def all_uninstallable(report):
    return all(r.kind == NO_INSTALL for r in report["results"].values())
