"""Independent rate census by direct binary polynomial gcds on anchored words."""
from qeclang.algebra.polynomial import WorkLimitExceeded
from .model import admit, check_groups


def _words(order, weight):
    """Visit fixed-popcount masks without a table of supports or site indices."""
    if not weight:
        yield 0
        return
    # Bit zero is forced. In the remaining bits, move the lowest run's
    # leading one left by one and pack its other ones against the low end.
    tail = (1 << (weight - 1)) - 1
    while tail.bit_length() < order:
        yield (tail << 1) | 1
        if not tail:
            return
        low = tail & -tail
        raised = tail + low
        tail = raised | ((raised ^ tail) >> (low.bit_length() + 1))


def _gcd(a, b, budget):
    """Cancel one leading coefficient per step, metering locally before each XOR."""
    room = budget.max_steps - budget.used
    steps = 0
    while a and b:
        if steps == room:
            budget.charge(steps)
            raise WorkLimitExceeded("rate recount exceeds max_steps")
        if a < b:
            a, b = b, a
        a ^= b << (a.bit_length() - b.bit_length())
        steps += 1
    budget.charge(steps)
    return a or b


def _add(groups, key, amount, limits):
    if key not in groups and len(groups) >= limits.max_groups:
        raise WorkLimitExceeded("rate recount exceeds max_groups")
    groups[key] = groups.get(key, 0) + amount


def recount(spec, budget, limits):
    """Return both anchored gcd histograms and all ordered pair gcd counts.

    Each seed histogram uses a direct gcd with x^L+1. For a pair it suffices
    to take the gcd of these two divisors, retaining repeated factors. No
    minimum-dimension filter applies to any of the three histograms.
    """
    populations = admit(spec, budget, limits)
    modulus = (1 << spec.order) | 1
    histograms = {}
    for weight, population in populations.items():
        groups = {}
        visited = 0
        for word in _words(spec.order, weight):
            _add(groups, _gcd(modulus, word, budget), 1, limits)
            visited += 1
        if visited != population:
            raise ArithmeticError("anchored support traversal disagrees with admitted population")
        histograms[weight] = groups
    left, right = histograms[spec.weight_a], histograms[spec.weight_b]
    check_groups(left, right, budget, limits)
    pairs = {}
    for a, count_a in left.items():
        for b, count_b in right.items():
            _add(pairs, _gcd(a, b, budget), count_a * count_b, limits)
    return left, right, pairs
