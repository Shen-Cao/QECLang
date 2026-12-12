"""Bounded redundant-row selection and reduction to checked integer evidence."""
from itertools import combinations
from pathlib import Path

import pytest

from qeclang.algebra import BinaryMatrix
from qeclang.constructions.records import load
from qeclang.decoding.minimum_certificate import MinimumLimitExceeded, make_minimum_correction
from qeclang.decoding.minimum_prices import propose_minimum_correction
from qeclang.decoding.redundant import producer
from qeclang.decoding.redundant.certificate import check_redundant_minimum, expand_checks
from qeclang.decoding.redundant.producer import propose_redundant_minimum as propose


GAP = BinaryMatrix((1, 11, 12), 4)


def test_a_single_violated_pair_closes_the_four_site_gap():
    assert propose_minimum_correction(GAP, 1, 3, max_iterations=0) is None
    proof = propose(GAP, 1, 3, pair_rows=1, max_pairs=2, max_iterations=0)
    assert proof["schema"] == "qeclang.redundant_minimum.v1"
    assert proof["combinations"] == [[0, 1]]
    assert proof["proof"]["prices"] == [1, 0, 0, 1]
    assert check_redundant_minimum(GAP, 1, proof)
    expanded, target = expand_checks(GAP, 1, proof["combinations"])
    for word in range(16):
        assert (expanded.matvec(word) == target) == (GAP.matvec(word) == 1)


def test_augmented_parity_returns_to_the_original_rows():
    matrix = BinaryMatrix((1, 1, 3, 5, 3), 3)
    assert propose_minimum_correction(matrix, 3, 7, max_entries=0) is None
    proof = propose(matrix, 3, 7, pair_rows=1, max_entries=0)
    assert proof["combinations"] == [[0, 2]]
    assert proof["proof"]["parity_rows"] == [1, 3, 4]
    assert check_redundant_minimum(matrix, 3, proof)


def test_heap_matches_full_pair_sort_under_every_syndrome_of_one_matrix():
    checks = BinaryMatrix((29, 4, 3, 12, 1, 2, 2, 7, 0, 24, 15), 5)
    for word in range(1 << checks.ncols):
        syndrome = checks.matvec(word)
        all_pairs = []
        for i, j in combinations(range(checks.nrows), 2):
            row = checks.rows[i] ^ checks.rows[j]
            if (row & word).bit_count() % 2 and row not in checks.rows:
                all_pairs.append((row.bit_count(), i, j, row))
        distinct = {}
        for _, i, j, row in sorted(all_pairs):
            distinct.setdefault(row, [i, j])
        for cap in (0, 1, 3, 7, 64):
            actual = producer._select(checks, syndrome, cap, 1000, 100, 100_000, 2*cap)
            assert actual == sorted(list(distinct.values())[:cap])


def test_duplicate_xors_and_existing_rows_do_not_reserve_an_extra_slot():
    matrix = BinaryMatrix((1, 11, 11, 0), 4)
    proof = propose(matrix, 1, 3, max_axis=5, max_indices=2, max_iterations=0)
    assert proof["combinations"] == [[0, 1]] and check_redundant_minimum(matrix, 1, proof)
    late = BinaryMatrix((1, 12, 11), 4)
    assert propose(late, 1, 3, pair_rows=1)["combinations"] == [[0, 2]]


def test_pair_count_is_admitted_before_enumeration_and_noop_checks_never_solve(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("unexpected pair traversal or price attempt")

    monkeypatch.setattr(producer, "propose_minimum_correction", forbidden)
    assert propose(BinaryMatrix((1, 0), 2), 1, 1) is None
    monkeypatch.setattr(producer, "_pairs", forbidden)
    with pytest.raises(MinimumLimitExceeded, match="max_pairs"):
        propose(GAP, 1, 3, max_pairs=1)
    assert propose(GAP, 1, 3, pair_rows=0, max_pairs=0) is None
    assert propose(GAP, 0, 0) is None
    with pytest.raises(ValueError, match="syndrome"):
        propose(GAP, 1, 0, pair_rows=0)


def test_expanded_shape_coefficient_bits_and_index_caps():
    # Four expanded rows and one pair of two-bit original indices.
    m, n = GAP.nrows + 1, GAP.ncols
    bits = m*n + m + 2*n + (m+n)*(63 + m.bit_length()) + 2*GAP.nrows.bit_length()
    proof = propose(GAP, 1, 3, pair_rows=1, max_bits=bits, max_axis=4, max_indices=2)
    assert check_redundant_minimum(GAP, 1, proof, max_bits=bits, max_axis=4, max_indices=2)
    for limits in (dict(max_bits=bits-1), dict(max_indices=1), dict(max_axis=4, pair_rows=2)):
        with pytest.raises(MinimumLimitExceeded):
            propose(GAP, 1, 3, **limits)


def test_one_price_call_and_zero_priced_auxiliary_preserve_direct_v1(monkeypatch):
    matrix = BinaryMatrix((1, 2), 2)
    calls = []

    def direct(expanded, syndrome, correction, **options):
        calls.append(options)
        assert expanded.rows == (1, 2, 3) and syndrome == 5
        return make_minimum_correction(expanded, syndrome, correction, [1, 0, 0])

    monkeypatch.setattr(producer, "propose_minimum_correction", direct)
    proof = propose(matrix, 1, 1, max_entries=123, max_iterations=4, scale=10)
    assert len(calls) == 1
    assert [calls[0][key] for key in ("max_entries", "max_iterations", "scale")] == [123, 4, 10]
    assert proof == make_minimum_correction(matrix, 1, 1, [1, 0])
    assert check_redundant_minimum(matrix, 1, proof)


@pytest.mark.parametrize("kwargs", [
    {"max_pairs": True}, {"pair_rows": -1}, {"pair_rows": 2**63}, {"max_indices": -1},
    {"max_entries": 1.5}, {"scale": 0}, {"max_iterations": 2**31},
])
def test_invalid_policies_fail_even_when_augmentation_is_unavailable(kwargs):
    with pytest.raises(ValueError):
        propose(GAP, 0, 0, **kwargs)


def test_nonminimal_feasible_word_is_inconclusive():
    assert propose(BinaryMatrix((1, 2), 3), 1, 5, max_entries=0) is None


def test_archived_a2_minimum_transfers_from_compact_rows():
    pytest.importorskip("scipy.optimize")
    case = Path(__file__).parents[1]/"examples/constructions/generalized_bicycle_a2.json"
    checks = load(case).lower().hz
    syndrome = 0x126102028b09084d
    candidate = 0x404000040000000000009004000028
    assert propose_minimum_correction(checks, syndrome, candidate) is None
    record = propose(checks, syndrome, candidate, pair_rows=32)
    assert check_redundant_minimum(checks, syndrome, record)
    assert 1 <= len(record["combinations"]) <= 32
    assert record["proof"]["weight"] == 8 and record["proof"]["correction"] == hex(candidate)
