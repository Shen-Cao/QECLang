"""Search for minimum correction prices using a bounded set of redundant rows."""
from heapq import heappush, heapreplace, merge
from math import comb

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


def _triples(first, second, last):
    """Enumerate increasing triples from three label masks without testing all triples."""
    if not last:
        return
    second &= (1 << (last.bit_length()-1)) - 1
    if not second:
        return
    first &= (1 << (second.bit_length()-1)) - 1
    for i in set_bits(first):
        for j in set_bits(second & ~((1 << (i+1)) - 1)):
            for k in set_bits(last & ~((1 << (j+1)) - 1)):
                yield i, j, k


def _mixed(m, syndrome):
    """Merge the five disjoint streams in lexicographic order, regardless of arity."""
    v = syndrome
    s = ((1 << m) - 1) ^ v
    return merge(_pairs(m, v), _triples(v, s, s), _triples(s, v, s),
                 _triples(s, s, v), _triples(v, v, v))


def _retain(checks, candidates, max_rows, max_axis, max_bits, max_indices):
    """Keep the lightest distinct new masks, preferring the first representation of each."""
    m, n = checks.shape
    seen = set(checks.rows)
    heap, indices = [], 0
    for position, support in enumerate(candidates):
        row = 0
        for i in support:
            row ^= checks.rows[i]
        if not row or row in seen:
            continue
        # Stream position implements the lexicographic tie break. A later
        # occurrence of an evicted mask cannot outrank its first occurrence.
        entry = (-row.bit_count(), -position, row, support)
        full = len(heap) == max_rows
        if full and entry <= heap[0]:
            continue
        needed = indices + len(support) - (len(heap[0][3]) if full else 0)
        # Replacing a pair with a triple can increase coefficient storage
        # even when the number of retained masks stays fixed.
        if not full or needed > indices:
            if needed > max_indices:
                raise MinimumLimitExceeded("redundant checks exceed max_indices")
            bits = needed*m.bit_length()
            if bits > max_bits:
                raise MinimumLimitExceeded("redundant check coefficients exceed max_bits")
            admit_minimum_shape(m+len(heap)+int(not full), n, max_axis=max_axis, max_bits=max_bits-bits)
        if full:
            seen.remove(heapreplace(heap, entry)[2])
        else:
            heappush(heap, entry)
        seen.add(row)
        indices = needed
    return sorted(list(support) for _, _, _, support in heap)


def _select(checks, syndrome, pair_rows, max_pairs, max_axis, max_bits, max_indices):
    m = checks.nrows
    violated = syndrome.bit_count()
    pairs = violated * (m - violated)
    if not pair_rows or not pairs:
        return []
    if pairs > max_pairs:
        raise MinimumLimitExceeded("opposite-syndrome pairs exceed max_pairs")
    return _retain(checks, _pairs(m, syndrome), pair_rows, max_axis, max_bits, max_indices)


def _select_triples(checks, syndrome, max_rows, max_candidates, max_axis, max_bits, max_indices):
    v = syndrome.bit_count()
    s = checks.nrows - v
    count = v*s + v*comb(s, 2) + comb(v, 3)
    if not max_rows or not count:
        return []
    if count > max_candidates:
        raise MinimumLimitExceeded("violated pairs and triples exceed max_candidates")
    return _retain(checks, _mixed(checks.nrows, syndrome), max_rows, max_axis, max_bits, max_indices)


def _attempt(checks, syndrome, correction, selector, rows, candidates, max_axis, max_bits,
             max_entries, max_iterations, scale, max_indices):
    for name, value in (rows, candidates, ("max_indices", max_indices), ("max_entries", max_entries)):
        if type(value) is not int or not 0 <= value < 2**63:
            raise ValueError(f"{name} must be a nonnegative bounded integer")
    if type(max_iterations) is not int or not 0 <= max_iterations < 2**31:
        raise ValueError("max_iterations must fit a nonnegative signed 32-bit integer")
    if type(scale) is not int or not 1 <= scale < 2**63:
        raise ValueError("scale must be a positive bounded integer")
    limits = dict(max_axis=max_axis, max_bits=max_bits)
    admit_minimum_input(checks, syndrome, correction, **limits)
    selected = selector(checks, syndrome, rows[1], candidates[1], max_axis, max_bits, max_indices)
    if not selected:
        return None
    expanded, target = expand_checks(checks, syndrome, selected, **limits, max_indices=max_indices)
    coefficient_bits = sum(map(len, selected))*checks.nrows.bit_length()
    proof = propose_minimum_correction(
        expanded, target, correction, max_axis=max_axis, max_bits=max_bits-coefficient_bits,
        max_entries=max_entries, max_iterations=max_iterations, scale=scale)
    if proof is None:
        return None
    if proof["correction"] != hex(correction):
        raise ValueError("price proposal bound a different correction")
    del expanded
    return compact_minimum(checks, syndrome, selected, proof, **limits, max_indices=max_indices)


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
    return _attempt(checks, syndrome, correction, _select, ("pair_rows", pair_rows), ("max_pairs", max_pairs),
                    max_axis, max_bits, max_entries, max_iterations, scale, max_indices)


def propose_triple_minimum(checks, syndrome, correction, *, max_rows=2048, max_candidates=100_000,
                           max_axis=4096, max_bits=8_000_000, max_entries=2_000_000,
                           max_iterations=10_000, scale=1_000_000, max_indices=16_384):
    """Try one price solve after selecting violated pairs and triples together.

    For v violated and s satisfied rows, the scan contains v*s pairs,
    v*binom(s,2) triples with one violation, and binom(v,3) with three.
    Reject an oversized scan before enumerating any candidate. Keep at
    most max_rows unique new XOR masks by weight, then lexicographic
    combination. Zero max_rows disables augmentation after validation.
    """
    return _attempt(checks, syndrome, correction, _select_triples, ("max_rows", max_rows),
                    ("max_candidates", max_candidates), max_axis, max_bits, max_entries,
                    max_iterations, scale, max_indices)


__all__ = ["propose_redundant_minimum", "propose_triple_minimum"]
