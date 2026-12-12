"""Generate sparse closed-support representatives by matching cyclic gaps."""
from collections import Counter

from qeclang.algebra.polynomial import WorkLimitExceeded


def _gaps(sites, order):
    return tuple(b - a for a, b in zip(sites, (*sites[1:], sites[0] + order)))


def _alignments(source, target, order, budget):
    """Find translations of a nonempty source by matching gap strings with KMP."""
    n = len(source)
    if n != len(target):
        return
    budget.charge(8*n)
    pattern = _gaps(source, order)
    ring = _gaps(target, order)
    border = [0]*n
    for end in range(1, n):
        length = border[end-1]
        while length and pattern[length] != pattern[end]:
            length = border[length-1]
        if pattern[length] == pattern[end]:
            border[end] = length + 1
    length = 0
    for end in range(2*n-1):
        gap = ring[end % n]
        while length and pattern[length] != gap:
            length = border[length-1]
        if pattern[length] == gap:
            length += 1
        if length == n:
            yield (target[end-n+1] - source[0]) % order
            length = border[-1]


def _pairs(columns, order, budget):
    for block, column in enumerate(columns):
        matches = _alignments(column, column, order, budget)
        period = min((shift for shift in matches if shift), default=order)
        if period < order:
            yield (block*order, block*order + period)
    shift = min(_alignments(columns[1], columns[0], order, budget), default=None)
    if shift is not None:
        yield (0, order + shift)


def _triples(columns, order, budget):
    for i, repeated in enumerate(columns):
        for j, other in enumerate(columns):
            if len(other) % 2 or len(other) > 2 * len(repeated):
                continue
            # |C_i XOR (C_j+d)|=|C_i| forces precisely half of C_j to cancel.
            budget.charge(len(repeated)*len(other))
            overlaps = Counter((a-b) % order for a in repeated for b in other)
            for shift, size in overlaps.items():
                if 2*size != len(other):
                    continue
                budget.charge(len(repeated)+len(other))
                remaining = set(repeated).symmetric_difference((b+shift) % order for b in other)
                target = tuple(sorted(remaining))
                last = min(_alignments(repeated, target, order, budget), default=None)
                if last is not None:
                    yield tuple(sorted((i*order, j*order + shift, i*order + last)))


def representatives(columns, order, weight, budget, max_obligations):
    """Generate one layer. All earlier closed representatives must be boundaries."""
    budget.charge()
    if weight == 1:
        rows = ((i*order,) for i, column in enumerate(columns) if not column)
    elif not all(columns):
        raise ValueError("higher layers require two nonempty columns")
    elif weight == 2:
        rows = _pairs(columns, order, budget)
    else:
        rows = _triples(columns, order, budget)
    result = set()
    for sites in rows:
        budget.charge()
        if sites not in result and len(result) >= max_obligations:
            raise WorkLimitExceeded("cyclic exclusions exceed max_obligations")
        result.add(sites)
    return tuple(sorted(result))
