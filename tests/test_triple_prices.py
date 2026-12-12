"""Exhaustive small-pool controls for bounded pairs and triples."""
from functools import reduce
from itertools import combinations
from math import comb
from operator import xor

import pytest

from qeclang.algebra import BinaryMatrix
from qeclang.decoding.minimum_certificate import MinimumLimitExceeded, make_minimum_correction
from qeclang.decoding.minimum_prices import propose_minimum_correction
from qeclang.decoding.redundant import check_redundant_minimum, expand_checks, producer
from qeclang.decoding.redundant.producer import propose_triple_minimum as propose


TOY = BinaryMatrix((1, 2, 7, 11), 5)


def _eligible(m, syndrome):
    return sorted(indices for arity in (2, 3) for indices in combinations(range(m), arity)
                  if sum((syndrome >> i) & 1 for i in indices) % 2)


def test_candidates_are_precisely_the_ordered_violated_pairs_and_triples():
    for m in range(9):
        for syndrome in range(1 << m):
            v = syndrome.bit_count()
            expected = _eligible(m, syndrome)
            assert len(expected) == v*(m-v) + v*comb(m-v, 2) + comb(v, 3)
            assert list(producer._mixed(m, syndrome)) == expected


def test_bounded_retention_agrees_with_complete_sort_and_deduplication():
    matrix = BinaryMatrix((29, 4, 3, 12, 1, 2, 2, 7, 0, 24, 15), 5)
    for word in range(1 << matrix.ncols):
        syndrome = matrix.matvec(word)
        eligible = _eligible(matrix.nrows, syndrome)
        full = {}
        for support in eligible:
            row = reduce(xor, (matrix.rows[i] for i in support))
            if row and row not in matrix.rows:
                full.setdefault(row, support)
        ranked = sorted((row.bit_count(), support) for row, support in full.items())
        for size in (0, 1, 2, 5, 64):
            result = producer._select_triples(matrix, syndrome, size, len(eligible), 100, 100_000, 3*size)
            assert result == sorted(list(indices) for _, indices in ranked[:size])


def test_all_three_violated_labels_close_a_gap_without_numerical_work():
    assert propose_minimum_correction(TOY, 7, 7, max_entries=0) is None
    assert producer.propose_redundant_minimum(TOY, 7, 7, max_entries=0) is None
    proof = propose(TOY, 7, 7, max_entries=0, max_candidates=4)
    assert proof["combinations"] == [[0, 1, 2], [0, 3], [1, 3], [2, 3]]
    assert check_redundant_minimum(TOY, 7, proof)
    matrix, syndrome = expand_checks(TOY, 7, proof["combinations"])
    for word in range(1 << TOY.ncols):
        assert (matrix.matvec(word) == syndrome) == (TOY.matvec(word) == 7)


def test_arity_does_not_override_lexicographic_ties():
    matrix = BinaryMatrix((5, 10, 3), 5)
    # [0,1,2] and [0,2] have equal XOR weight. Only the former is disjoint
    # from the violated original check, so the one-slot result detects order.
    assert producer.propose_redundant_minimum(matrix, 4, 5, pair_rows=1, max_entries=0) is None
    record = propose(matrix, 4, 5, max_rows=1, max_candidates=3, max_entries=0)
    assert record["combinations"] == [[0, 1, 2]]
    assert check_redundant_minimum(matrix, 4, record)


def test_replacing_a_pair_by_a_triple_charges_the_extra_index_and_bits():
    matrix = BinaryMatrix((1, 14, 12), 4)
    # The first admissible pair XOR weighs four. The subsequent triple weighs two.
    policy = dict(max_rows=1, max_candidates=3, max_axis=4, max_indices=3, max_bits=562)
    record = propose(matrix, 1, 1, **policy)
    assert record["combinations"] == [[0, 1, 2]]
    for name, cap in (("max_indices", 2), ("max_bits", 561), ("max_axis", 3)):
        with pytest.raises(MinimumLimitExceeded, match=name):
            propose(matrix, 1, 1, **{**policy, name: cap})


def test_no_scan_before_admission_or_price_solve_without_new_rows(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("unexpected traversal or price solve")

    monkeypatch.setattr(producer, "propose_minimum_correction", forbidden)
    assert propose(BinaryMatrix((1, 1, 1), 1), 7, 1, max_candidates=1) is None
    monkeypatch.setattr(producer, "_mixed", forbidden)
    with pytest.raises(MinimumLimitExceeded, match="max_candidates"):
        propose(TOY, 7, 7, max_candidates=3)
    assert propose(TOY, 7, 7, max_rows=0, max_candidates=0) is None
    with pytest.raises(ValueError, match="syndrome"):
        propose(TOY, 7, 0, max_rows=0)


def test_single_price_call_compacts_unused_rows_to_the_direct_schema(monkeypatch):
    matrix = BinaryMatrix((1, 14, 12), 4)
    calls = []

    def checked(expanded, target, correction, **limits):
        calls.append(limits)
        assert expanded.rows == (1, 14, 12, 3) and target == 9
        return make_minimum_correction(expanded, target, correction, [1, 0, 0, 0])

    monkeypatch.setattr(producer, "propose_minimum_correction", checked)
    result = propose(matrix, 1, 1, max_rows=1, max_entries=50, max_iterations=2, scale=30)
    assert result == make_minimum_correction(matrix, 1, 1, [1, 0, 0])
    assert len(calls) == 1
    assert [calls[0][k] for k in ("max_entries", "max_iterations", "scale")] == [50, 2, 30]


@pytest.mark.parametrize("options", [
    {"max_rows": True}, {"max_rows": -1}, {"max_candidates": 1.0}, {"max_candidates": 2**63},
    {"max_indices": False}, {"max_iterations": 2**31}, {"scale": 0}, {"max_entries": -1},
])
def test_invalid_limits_are_rejected_before_empty_augmentation(options):
    with pytest.raises(ValueError):
        propose(TOY, 0, 0, **options)
