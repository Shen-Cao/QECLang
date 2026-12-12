"""Independent minimum-support replay by products of two binary subspaces."""
from collections import Counter
from itertools import combinations

from qeclang.algebra.polynomial import WorkLimitExceeded
from .model import admit, charge


def _basis(rows, limits, usage):
    """Eliminate the highest occupied column using the original input rows."""
    pivots = {}
    for row in rows:
        charge(limits, usage, "steps", 1)
        while row:
            position = row.bit_length()
            if position not in pivots:
                pivots[position] = row
                break
            charge(limits, usage, "steps", 1)
            row ^= pivots[position]
    return tuple(pivots.values())


def _reserve(spaces, limits, usage):
    """Admit the whole traversal before any exponential shift or table allocation."""
    words = steps = 0
    for basis in spaces:
        rank = len(basis)
        if not rank:
            continue
        remaining = limits.max_words - usage["words"] - words
        if remaining < 0 or rank >= (remaining + 1).bit_length():
            raise WorkLimitExceeded("support replay exceeds max_words")
        head = rank // 2
        if head >= limits.max_table_entries.bit_length():
            raise WorkLimitExceeded("support replay exceeds max_table_entries")
        tail = rank - head
        words += (1 << rank) - 1
        # One table fill per entry. In the other half, each basis vector
        # occurs in exactly half of the coefficient masks.
        steps += (1 << head) + (1 << tail) + tail * (1 << (tail - 1))
    charge(limits, usage, "steps", steps)
    charge(limits, usage, "words", words)


def _words(basis, usage):
    if not basis:
        return
    split = len(basis) // 2
    usage["peak_table_entries"] = max(usage["peak_table_entries"], 1 << split)
    table = [0]
    for generator in basis[:split]:
        table.extend(table[i] ^ generator for i in range(len(table)))
    for coefficients in range(1 << (len(basis) - split)):
        tail = 0
        while coefficients:
            bit = coefficients & -coefficients
            tail ^= basis[split + bit.bit_length() - 1]
            coefficients ^= bit
        for head in table:
            if head != tail:
                yield head ^ tail


def _minima(spaces, css, n, limits, usage):
    minimum, counts, overflow = None, {}, False
    for basis in spaces:
        for word in _words(basis, usage):
            support = word
            if not css:
                z = word >> n
                support = (word ^ (z << n)) | z
            weight = support.bit_count()
            if minimum is None or weight < minimum:
                minimum, counts, overflow = weight, {}, False
            if weight != minimum or overflow:
                continue
            if support in counts:
                counts[support] += 1
            elif len(counts) < limits.max_supports:
                counts[support] = 1
            else:
                overflow = True
    if overflow:
        raise WorkLimitExceeded("minimum support count exceeds max_supports")
    if css:
        # A mixed word can be minimal only when both pure supports coincide.
        charge(limits, usage, "steps", len(counts))
        for support, occurrences in counts.items():
            if occurrences == 2:
                counts[support] = 3
    return minimum, counts


def _summarize(counts, minimum, limits, usage):
    size = len(counts)
    charge(limits, usage, "steps", size * (2 + size.bit_length()))
    pairs = size * (size - 1) // 2 + sum(m > 1 for m in counts.values())
    charge(limits, usage, "pairs", pairs)
    frequencies = Counter()
    for m in counts.values():
        if m > 1:
            frequencies[minimum] += m * (m - 1) // 2
    for (a, p), (b, q) in combinations(counts.items(), 2):
        frequencies[(a & b).bit_count()] += p * q
    charge(limits, usage, "steps", len(frequencies) * (1 + len(frequencies).bit_length()))
    supports = [[hex(mask), multiplicity] for mask, multiplicity in sorted(counts.items())]
    return supports, [[overlap, amount] for overlap, amount in sorted(frequencies.items())]


def replay_profile(code, limits, usage):
    """Recover the minimum support profile of a previously admitted finite code.

    Signed stabilizers exclude -I at construction, so each binary label
    represents exactly one group element even with dependent generators.
    """
    css = admit(code, limits) == "css"
    if css:
        spaces = tuple(_basis(matrix.rows, limits, usage) for matrix in (code.hx, code.hz))
    else:
        rows = (row.x | (row.z << code.n) for row in code.generators)
        spaces = (_basis(rows, limits, usage),)
    _reserve(spaces, limits, usage)
    minimum, counts = _minima(spaces, css, code.n, limits, usage)
    supports, intersections = _summarize(counts, minimum, limits, usage)
    return dict(n=code.n, k=code.n - sum(map(len, spaces)), minimum_weight=minimum,
                multiplicity=sum(counts.values()), supports=supports, intersections=intersections)
