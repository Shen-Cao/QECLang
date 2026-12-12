"""Count fixed-weight multiples and verify their lexicographic support ranks."""
from collections import Counter

from .model import split_size


def _powers(order, divisor, budget):
    """Remainders of successive monomials by a single companion shift."""
    budget.charge(order)
    leading = 1 << (divisor.bit_length() - 1)
    value = int(divisor != 1)
    residues = []
    for _ in range(order):
        residues.append(value)
        value <<= 1
        if value & leading:
            value ^= divisor
    return residues


def _residue(sites, powers):
    result = 0
    for site in sites:
        result ^= powers[site]
    return result


def _choices(start, stop, size):
    """Tuples from [start, stop), storing only the current combination."""
    sites = list(range(start, start + size))
    while True:
        yield tuple(sites)
        for i in range(size - 1, -1, -1):
            if sites[i] < stop - size + i:
                sites[i] += 1
                for j in range(i + 1, size):
                    sites[j] = sites[j - 1] + 1
                break
        else:
            return


def _validate(support, order, weight, start, budget):
    if type(support) is not tuple or len(support) != weight:
        raise ValueError("expected a support tuple of the requested weight")
    budget.charge(weight)
    previous = -1
    for site in support:
        if type(site) is not int or not previous < site < order:
            raise ValueError("support must be strictly increasing and in range")
        previous = site
    if start and support[0] != 0:
        raise ValueError("anchored support must contain zero")


def count_and_rank(order, divisor, weight, anchored, support, budget, limits):
    """Return population and optionally zero-based rank after divisor admission.

    The split is unique for each full support. At right minimum r the
    histogram holds precisely the left halves ending below r. Their relative
    order takes precedence over the right half when comparing full supports.
    """
    start, h, t = split_size(order, weight, anchored, budget, limits)
    if support is not None:
        _validate(support, order, weight, start, budget)
    if not t:
        count = int(not start or divisor == 1)
        if support is not None and not count:
            raise ValueError("forced monomial is not divisible by the specified divisor")
        return count, None if support is None else 0

    powers = _powers(order, divisor, budget)
    anchor = powers[0] if start else 0
    if support is not None:
        budget.charge(weight)
        left, right = support[start:start+h], support[start+h:]
        left_key = _residue(left, powers)
        if left_key ^ _residue(right, powers) ^ anchor:
            raise ValueError("support is not divisible by the specified divisor")

    counts, earlier = Counter(), Counter()
    if not h:
        counts[0] = 1
    total = rank = 0
    for r in range(start + h, order - t + 1):
        if h:
            for head in _choices(start, r - 1, h - 1):
                prefix = (*head, r - 1)
                key = _residue(prefix, powers)
                counts[key] += 1
                if support is not None and prefix < left:
                    earlier[key] += 1
        for tail in _choices(r + 1, order, t - 1):
            suffix = (r, *tail)
            key = _residue(suffix, powers) ^ anchor
            total += counts[key]
            if support is not None:
                rank += earlier[key]
                # The target prefix is available only after its final site.
                if (not left or left[-1] < r) and key == left_key and suffix < right:
                    rank += 1
    return total, None if support is None else rank
