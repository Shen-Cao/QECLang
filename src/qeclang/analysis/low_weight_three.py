"""Streaming syndrome-class triples for weight-three CSS exclusion.

Units and within-class stars reduce every remaining weight-three possibility
to least-site representatives of three distinct nonzero column classes. No
physical-support triples or quadratic list of class pairs is materialized.
"""
from qeclang.algebra.polynomial import WorkLimitExceeded
from .low_weight_support import producer_targets, reader_targets

MEMBERSHIP_ROW_BITS = 16


def reserve_three_workspace(code, opposite, limits, cost, *, reserved=0):
    """Bound packed syndrome keys, class metadata and linear reader buffers.

    max_bits counts payload proxies, not Python allocation overhead. Packed keys
    have opposite.nrows bits even when their corresponding columns are sparse.
    Sixteen additional bits per emitted proof row account for its minimum array
    delimiters separately from the coefficient-index payload.
    """
    n = code.n
    extra = (2 * n + 2) * opposite.nrows + 8 * n * max(1, n.bit_length()) if n else 0
    if cost + extra + reserved > limits["max_bits"]:
        raise WorkLimitExceeded("weight-three class-key/reader workspace exceeds max_bits")
    return cost + extra


def _class_keys(incidence, meter):
    """Build distinct nonzero syndrome keys in increasing least-site order."""
    keys, representatives, positions = [], [], {}
    for site, column in enumerate(incidence):
        meter.charge()
        word = 0
        for check in column:
            meter.charge()
            word |= 1 << check
        if word and word not in positions:
            positions[word] = len(keys)
            keys.append(word)
            representatives.append(site)
    return keys, representatives, positions


def producer_targets_three(incidence, meter):
    """Old units/stars, then lexicographic representative triples via (a,b)."""
    yield from producer_targets(incidence, 2, meter)
    keys, representatives, positions = _class_keys(incidence, meter)
    for first in range(len(keys)):
        meter.charge()
        for second in range(first + 1, len(keys)):
            meter.charge()
            third = positions.get(keys[first] ^ keys[second])
            if third is not None and third > second:
                meter.charge()
                yield ((1 << representatives[first]) | (1 << representatives[second])
                       | (1 << representatives[third]))


def reader_targets_three(incidence, meter):
    """Regenerate complete coverage using (a,c) and a linear pending buffer.

    An ordered second-index scan yields lexicographic (a,b,c) order in total
    quadratic class work. Empty buffers skip that scan. This traversal never
    invokes the producer or stores all triples.
    """
    yield from reader_targets(incidence, 2, meter)
    keys, representatives, positions = _class_keys(incidence, meter)
    for first in range(len(keys)):
        meter.charge()
        pending = {}
        for third in range(first + 1, len(keys)):
            meter.charge()
            second = positions.get(keys[first] ^ keys[third])
            if second is not None and first < second < third:
                pending[second] = third
        if pending:
            meter.charge(len(keys) - first - 1)
            for second in range(first + 1, len(keys)):
                third = pending.get(second)
                if third is not None:
                    meter.charge()
                    yield representatives[first], representatives[second], representatives[third]
