"""Enumerated syndrome fibers and adversarial integer minimum-correction proofs."""
from itertools import product
import json

import pytest

from qeclang.algebra import BinaryMatrix, SparseBinaryMatrix
from qeclang.analysis.certificate_io import presentation_fingerprint
from qeclang.decoding.minimum_certificate import (
    MinimumLimitExceeded, admit_minimum_input, admit_minimum_shape, check_minimum_correction,
    make_minimum_correction,
)


def _exercise(rows, n):
    checks, m = BinaryMatrix(rows, n), len(rows)
    solutions = {}
    for correction in range(1 << n):
        syndrome = sum(((row & correction).bit_count() % 2) << i for i, row in enumerate(rows))
        solutions.setdefault(syndrome, []).append(correction)
    policies = [None]
    for mask in range(1 << m):
        if all(sum((row >> j) & (mask >> i) & 1 for i, row in enumerate(rows)) % 2 for j in range(n)):
            policies.append([i for i in range(m) if mask >> i & 1])
            break
    accepted = parity_only = 0
    for label, words in solutions.items():
        minimum = min(map(int.bit_count, words))
        for values in product(*[(0, 1) if label >> i & 1 else (0,) for i in range(m)]):
            loads = [sum(p for row, p in zip(rows, values) if row >> j & 1) for j in range(n)]
            capacity = max([1, *loads])
            lower = (sum(values)+capacity-1)//capacity
            for word, parity in product(words, policies):
                # Round the dual bound up to the nearest allowed weight parity.
                bound = lower
                if parity is not None:
                    odd = sum((label >> i) & 1 for i in parity) % 2
                    bound += (odd-bound) % 2
                proof = make_minimum_correction(checks, label, word, list(values), parity_rows=parity)
                assert bound <= minimum
                assert (proof is not None) == (bound == word.bit_count())
                if proof is not None:
                    assert proof["weight"] == minimum and proof["capacity"] == capacity
                    assert check_minimum_correction(checks, label, proof)
                    accepted += 1
                    parity_only += int(lower < minimum)
    return accepted, parity_only


def test_every_small_binary_matrix_correction_and_binary_price_vector():
    certified = strengthened = 0
    for m, n in product(range(4), repeat=2):
        for rows in product(range(1 << n), repeat=m):
            a, b = _exercise(rows, n)
            certified += a
            strengthened += b
    assert (certified, strengthened) == (12_285, 2_912)


def test_parity_can_close_a_gap_and_all_input_lists_are_detached():
    checks = BinaryMatrix.identity(3)
    prices, rows = [1, 1, 0], [0, 1, 2]
    assert make_minimum_correction(checks, 7, 7, prices) is None
    proof = make_minimum_correction(checks, 7, 7, prices, parity_rows=rows)
    prices.clear()
    rows.clear()
    assert proof["prices"] == [1, 1, 0] and proof["parity_rows"] == [0, 1, 2]
    assert proof["source"] == presentation_fingerprint(checks)
    assert check_minimum_correction(checks, 7, json.loads(json.dumps(proof)))
    with pytest.raises(ValueError, match="lighter"):
        check_minimum_correction(checks, 7, {**proof, "parity_rows": None})
    assert make_minimum_correction(checks, 1, 1, [0, 0, 0]) is None
    assert make_minimum_correction(checks, 1, 1, [0, 0, 0], parity_rows=[0, 1, 2])["weight"] == 1


def test_feasible_nonminimum_at_exact_parity_boundary_is_rejected():
    checks = BinaryMatrix((3, 5, 9), 4)
    proof = make_minimum_correction(checks, 7, 1, [1]*3, parity_rows=[0, 1, 2])
    assert make_minimum_correction(checks, 7, 14, [1]*3, parity_rows=[0, 1, 2]) is None
    with pytest.raises(ValueError, match="lighter"):
        check_minimum_correction(checks, 7, {**proof, "weight": 3, "correction": "0xe"})


def test_zero_width_identity_and_unused_rows_still_require_valid_evidence():
    empty = BinaryMatrix((), 0)
    proof = make_minimum_correction(empty, 0, 0, [], parity_rows=[], max_axis=0, max_bits=0)
    assert proof["weight"] == 0 and proof["capacity"] == 1
    assert check_minimum_correction(empty, 0, proof, max_axis=0, max_bits=0)
    checks = BinaryMatrix((0, 1, 2), 2)
    zero = make_minimum_correction(checks, 0, 0, [0, 0, 0])
    for field, value in (("prices", [1, 0, 0]), ("parity_rows", []), ("parity_rows", [0, 2])):
        with pytest.raises(ValueError):
            check_minimum_correction(checks, 0, {**zero, field: value})
    with pytest.raises(ValueError, match="all-ones"):
        make_minimum_correction(checks, 0, 0, [0]*3, parity_rows=[1])


def test_canonical_record_rejects_bool_aliases_mutations_and_foreign_bindings():
    checks = BinaryMatrix((1, 2, 3), 2)
    proof = make_minimum_correction(checks, 5, 1, [1, 0, 0], parity_rows=[0, 1])
    for field, value in (
        ("schema", "unknown"), ("extra", 1), ("source", None), ("syndrome", "0x05"),
        ("correction", "0x01"), ("correction", "0x2"), ("correction", True), ("correction", "0x4"),
        ("weight", True), ("weight", 1.0), ("capacity", True), ("capacity", 2),
        ("prices", [True, 0, 0]), ("prices", [-1, 0, 0]), ("prices", [2**63, 0, 0]),
        ("prices", (1, 0, 0)), ("prices", [1]), ("prices", [1, 1, 0]),
        ("parity_rows", [0, True]), ("parity_rows", [1, 0]), ("parity_rows", [0, 0, 2]),
        ("parity_rows", [0, 3]), ("parity_rows", (0, 1)),
    ):
        with pytest.raises(ValueError):
            check_minimum_correction(checks, 5, {**proof, field: value})
    with pytest.raises(ValueError):
        check_minimum_correction(checks, 4, proof)
    with pytest.raises(ValueError):
        check_minimum_correction(BinaryMatrix((1, 2, 1), 2), 5, proof)


def test_wide_masks_and_large_price_sums_keep_exact_capacity():
    checks = BinaryMatrix((1 << 128,)*70, 129)
    syndrome = (1 << 70)-1
    proof = make_minimum_correction(checks, syndrome, 1 << 128, [2**63-1]*70)
    assert proof["capacity"] == 70*(2**63-1)
    assert check_minimum_correction(checks, syndrome, proof)


def test_shared_preflight_rejects_oversize_before_materialization_and_impossible_corrections():
    checks = BinaryMatrix.identity(3)
    assert admit_minimum_input(checks, 5, 5) is None
    for syndrome, word in ((1, 0), (True, 1), (1, True), (8, 0), (0, 8), (-1, 0), (1, 1.0)):
        with pytest.raises(ValueError):
            admit_minimum_input(checks, syndrome, word)
    with pytest.raises(ValueError):
        admit_minimum_input(SparseBinaryMatrix.from_packed(checks), 0, 0)
    proof = make_minimum_correction(checks, 5, 5, [1, 0, 1])
    for kwargs in ({"max_axis": 2}, {"max_axis": True}, {"max_bits": 0}, {"max_bits": 2**63}):
        with pytest.raises(ValueError):
            make_minimum_correction(checks, 5, 5, [1, 0, 1], **kwargs)
        with pytest.raises(ValueError):
            check_minimum_correction(checks, 5, proof, **kwargs)
    with pytest.raises(ValueError, match="max_axis"):
        check_minimum_correction(BinaryMatrix((), 1 << 80), 0, {})


def test_preflight_for_unexpanded_check_shapes():
    assert admit_minimum_shape(3, 3, max_axis=3, max_bits=408) is None
    with pytest.raises(MinimumLimitExceeded, match="max_bits"):
        admit_minimum_shape(3, 3, max_bits=407)
    with pytest.raises(MinimumLimitExceeded, match="max_axis"):
        admit_minimum_shape(0, 1 << 80)
    for dims in ((True, 0), (0, False), (0, -1), (2.0, 3)):
        with pytest.raises(ValueError, match="dimensions"):
            admit_minimum_shape(*dims)
