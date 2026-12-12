"""Regenerate sparse syndrome obligations directly from the two column patterns."""
from bisect import bisect_left
from heapq import merge
from itertools import groupby

from qeclang.algebra.polynomial import WorkLimitExceeded


def _first_match(pattern, target, order, budget, *, positive=False):
    """Any matching translate must hit the first check in the target."""
    if len(pattern) != len(target):
        return None
    budget.charge(len(pattern) + len(target))
    pivot = min(target)
    best = order
    for site in pattern:
        shift = (pivot - site) % order
        if shift >= best or (positive and shift == 0):
            continue
        budget.charge(len(pattern))
        if all((check + shift) % order in target for check in pattern):
            best = shift
    return best if best < order else None


def _differences(pattern, offset, order):
    """Read a sorted cyclic difference list without copying the input."""
    split = bisect_left(pattern, offset)
    for i in range(split, len(pattern)):
        yield pattern[i] - offset
    for i in range(split):
        yield pattern[i] - offset + order


def _triples(patterns, order, budget):
    for i, anchor in enumerate(patterns):
        budget.charge(len(anchor))
        checks = set(anchor)
        for j, second in enumerate(patterns):
            # The first and third columns have size m. For the second
            # column to turn one into the other it must overlap on half
            # its entries. Each matched check contributes one difference.
            m, n = len(anchor), len(second)
            if n % 2 or n > 2 * m:
                continue
            budget.charge(n * (m + 1) * (1 + n.bit_length()))
            streams = (_differences(anchor, offset, order) for offset in second)
            for d, hits in groupby(merge(*streams)):
                if sum(1 for _ in hits) != n // 2:
                    continue
                budget.charge(m + n)
                residual = checks.symmetric_difference((site + d) % order for site in second)
                e = _first_match(anchor, residual, order, budget)
                if e is not None:
                    # The residual is nonempty and differs from both inputs.
                    yield tuple(sorted((i * order, j * order + d, i * order + e)))


def coverage(patterns, order, weight, budget, max_obligations):
    """Return the sorted representatives for one layer, given preceding exclusions.

    A common translation sets the first site to zero within its block. The
    least positive period generates all within-block collisions. Once those
    are excluded, equivalent translates of a column can be interchanged in
    cross-block pairs and triples by adding a sum of checked pair identities.
    """
    budget.charge()
    if type(weight) is not int or weight not in (1, 2, 3):
        raise ValueError("expected a weight from one through three")
    obligations = set()

    def add(support):
        budget.charge()
        if support not in obligations and len(obligations) >= max_obligations:
            raise WorkLimitExceeded("cyclic layer exceeds max_obligations")
        obligations.add(support)

    if weight == 1:
        for i, pattern in enumerate(patterns):
            if not pattern:
                add((i * order,))
    elif all(patterns):
        if weight == 2:
            budget.charge(sum(map(len, patterns)))
            left, right = map(set, patterns)
            for i, target in enumerate((left, right)):
                p = _first_match(patterns[i], target, order, budget, positive=True)
                if p is not None:
                    add((i * order, i * order + p))
            d = _first_match(patterns[1], left, order, budget)
            if d is not None:
                add((0, order + d))
        else:
            for triple in _triples(patterns, order, budget):
                add(triple)
    budget.charge(len(obligations) * len(obligations).bit_length())
    return tuple(sorted(obligations))
