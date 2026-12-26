from dataclasses import dataclass

from .result import NO_INSTALL

FEWEST, MOST = 9, 40


def spread(items, most):
    if len(items) <= most:
        return items
    return [items[round(i * (len(items) - 1) / (most - 1))] for i in range(most)]


def samples(minors):
    """Where to start: the first release of each minor, and the very last one.

    Bugs often arrive in x.y.0 and are gone by x.y.1, so evenly spaced
    releases would step right over them.
    """
    everything = list(range(len(minors)))
    starts = [i for i in everything if i == 0 or minors[i] != minors[i - 1]]
    picked = spread(starts, MOST - 1) + [everything[-1]]
    return sorted({*picked, *(spread(everything, FEWEST) if len(picked) < FEWEST else ())})


def search(todo, run):
    """run takes a list of indexes and gives back {index: Result}."""
    results = {}
    while todo:
        results.update(run(todo))
        done = sorted(results)
        todo = [
            (a + b) // 2
            for a, b in zip(done, done[1:])
            if b - a > 1 and not results[a].same(results[b])
        ]
    return results


@dataclass(frozen=True)
class Group:
    first: int
    last: int
    results: tuple


def group(results):
    groups = []
    for i in sorted(results):
        if groups and groups[-1][-1][1].same(results[i]):
            groups[-1].append((i, results[i]))
        else:
            groups.append([(i, results[i])])
    return [Group(g[0][0], g[-1][0], tuple(r for _, r in g)) for g in groups]


def changes(groups):
    """Pairs (last release before, first release after) for each change.

    A release that won't install says nothing about the package's behaviour,
    so those are stepped over and the pair can be more than one release apart.
    """
    real = [g for g in groups if g.results[0].kind != NO_INSTALL]
    return [
        (a.last, b.first)
        for a, b in zip(real, real[1:])
        if not a.results[-1].same(b.results[0])
    ]
