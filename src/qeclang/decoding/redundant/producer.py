"""Search for minimum correction prices using a bounded set of redundant rows."""
from heapq import heappush, heapreplace

from qeclang.algebra.binary import set_bits
from ..minimum_certificate import MinimumLimitExceeded, admit_minimum_input, admit_minimum_shape
from ..minimum_prices import propose_minimum_correction
from .certificate import compact_minimum, expand_checks


def _pairs(m, syndrome):
    """Visit opposite-syndrome pairs once, in increasing lexicographic order."""
    satisfied = ((1 << m) - 1) ^ syndrome
    for i in range(m):
        opposite = satisfied if (syndrome >> i) & 1 else syndrome
        for j in set_bits(opposite & ~((1 << (i+1)) - 1)):
            yield i, j


def _select(checks, syndrome, pair_rows, max_pairs, max_axis, max_bits, max_indices):
    m, n = checks.shape
    violated = syndrome.bit_count()
    pairs = violated * (m - violated)
    if not pair_rows or not pairs:
        return []
    if pairs > max_pairs:
        raise MinimumLimitExceeded("opposite-syndrome pairs exceed max_pairs")
    seen = set(checks.rows)
    heap = []
    for i, j in _pairs(m, syndrome):
        row = checks.rows[i] ^ checks.rows[j]
        if not row or row in seen:
            continue
        # The worst retained key is at the heap root. A later occurrence
        # of an evicted mask can never improve on its first pair of indices.
        entry = (-row.bit_count(), -i, -j, row)
        if len(heap) < pair_rows:
            size = len(heap) + 1
            if 2*size > max_indices:
                raise MinimumLimitExceeded("redundant pairs exceed max_indices")
            bits = 2*size*m.bit_length()
            if bits > max_bits:
                raise MinimumLimitExceeded("redundant pair coefficients exceed max_bits")
            admit_minimum_shape(m+size, n, max_axis=max_axis, max_bits=max_bits-bits)
            heappush(heap, entry)
        elif entry > heap[0]:
            seen.remove(heapreplace(heap, entry)[-1])
        else:
            continue
        seen.add(row)
    return sorted([-i, -j] for _, i, j, _ in heap)


def propose_redundant_minimum(checks, syndrome, correction, *, pair_rows=32, max_pairs=100_000,
                              max_axis=4096, max_bits=8_000_000, max_entries=2_000_000,
                              max_iterations=10_000, scale=1_000_000, max_indices=16_384):
    """Attempt a single augmented-system price proposal for a feasible correction.

    The caller can first try the original system. Only pairs containing
    exactly one violated row can create a new violated check. Prioritize
    lighter XORs, breaking ties by original row indices. Retain at most
    pair_rows new masks. The expanded verifier's bit proxy and coefficient
    indices are reserved as that set grows. Python object overhead and
    transient arithmetic are outside the proxy.

    Return a compact verified proof, or None when no usable row or price
    proof was found. Zero pair_rows disables augmentation after validation.
    """
    for name, value in (("pair_rows", pair_rows), ("max_pairs", max_pairs),
                        ("max_indices", max_indices), ("max_entries", max_entries)):
        if type(value) is not int or not 0 <= value < 2**63:
            raise ValueError(f"{name} must be a nonnegative bounded integer")
    if type(max_iterations) is not int or not 0 <= max_iterations < 2**31:
        raise ValueError("max_iterations must fit a nonnegative signed 32-bit integer")
    if type(scale) is not int or not 1 <= scale < 2**63:
        raise ValueError("scale must be a positive bounded integer")
    limits = dict(max_axis=max_axis, max_bits=max_bits)
    admit_minimum_input(checks, syndrome, correction, **limits)
    pairs = _select(checks, syndrome, pair_rows, max_pairs, max_axis, max_bits, max_indices)
    if not pairs:
        return None
    expanded, target = expand_checks(checks, syndrome, pairs, **limits, max_indices=max_indices)
    coefficient_bits = 2*len(pairs)*checks.nrows.bit_length()
    proof = propose_minimum_correction(
        expanded, target, correction, max_axis=max_axis, max_bits=max_bits-coefficient_bits,
        max_entries=max_entries, max_iterations=max_iterations, scale=scale)
    if proof is None:
        return None
    if proof["correction"] != hex(correction):
        raise ValueError("price proposal bound a different correction")
    del expanded
    return compact_minimum(checks, syndrome, pairs, proof, **limits, max_indices=max_indices)


__all__ = ["propose_redundant_minimum"]
