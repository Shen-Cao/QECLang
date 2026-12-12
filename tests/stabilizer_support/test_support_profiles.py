"""Scientific claims and admission controls for product-unitary obstructions."""
from copy import deepcopy
from dataclasses import replace

import pytest

from qeclang.algebra import BinaryMatrix
from qeclang.codes import CSSCode, Pauli, StabilizerCode
from qeclang.analysis.stabilizer_support import (
    SupportLimits, certify_support_comparison, certify_support_profile,
    check_support_comparison, check_support_profile, producer,
)


LIMITS = SupportLimits()


def css(n, x=(), z=()):
    return CSSCode(BinaryMatrix(x, n), BinaryMatrix(z, n))


def test_signed_phases_change_presentation_but_not_the_comparison():
    bell = css(2, (3,), (3,))
    changed = StabilizerCode(2, (Pauli(3, 0, 2), Pauli(0, 3), Pauli(3, 3, 2)))
    row = certify_support_comparison(bell, changed)
    assert row["status"] == "unresolved" and row["reason"] == "matching_invariants"
    assert row["left"]["source"] != row["right"]["source"]
    for side in ("left", "right"):
        data = row[side]
        assert data["supports"] == [["0x3", 3]]
        assert data["intersections"] == [[2, 3]]
    assert row["usage"]["pairs"] == 2
    assert row["usage"]["words"] == 5
    assert check_support_comparison(bell, changed, row)["result_status"] == "unresolved"


def test_minimum_is_over_the_group_not_the_supplied_rows():
    code = css(6, (0b111111, 0b111110, 0b111101))
    record = certify_support_profile(code)
    assert record["minimum_weight"] == 1 and record["supports"] == [["0x1", 1], ["0x2", 1]]
    assert record["intersections"] == [[0, 1]]
    rebased = css(6, (0b111100, 1, 2))
    assert check_support_profile(rebased, record)["status"] == "invalid_record"
    assert certify_support_comparison(code, rebased)["status"] == "unresolved"


@pytest.mark.parametrize("right,reason", [
    (css(5, (1, 2)), "n"),
    (css(6, (3,)), "k"),
    (css(6, (1, 2)), "minimum_weight"),
    (css(6, (7, 3)), "minimum_weight"),
    (css(6, (3, 6)), "multiplicity"),
    (css(6, (3, 12)), "matching_invariants"),
])
def test_profile_criterion_and_no_false_equivalence(right, reason):
    left = css(6, (3, 12))
    result = certify_support_comparison(left, right)
    assert result["reason"] == reason
    status = "unresolved" if reason == "matching_invariants" else "inequivalent"
    assert result["status"] == status
    review = check_support_comparison(left, right, result)
    assert review["status"] == "checked" and review["result_status"] == status


def test_reader_elimination_and_traversal_are_independent(monkeypatch):
    left = css(6, z=(7, 56))
    right = css(6, z=(7, 28))
    evidence = certify_support_comparison(left, right)

    def forbidden(*args, **kwargs):
        pytest.fail("reader invoked producer code")

    for target, name in ((producer, "_profile"), (producer, "_minima"), (BinaryMatrix, "row_basis"),
                         (BinaryMatrix, "rank")):
        monkeypatch.setattr(target, name, forbidden)
    review = check_support_comparison(left, right, evidence)
    assert review["status"] == "checked" and review["criterion"] == "intersection_histogram"
    assert review["left"]["intersections"] == [[0, 1]]
    assert review["right"]["intersections"] == [[1, 1]]


def test_bounded_empty_rank_and_signed_word_guard():
    n = 1 << 40
    free = StabilizerCode(n, ())
    cap = replace(LIMITS, max_axis=n, max_matrix_bits=0, max_table_entries=0, max_words=0)
    row = certify_support_profile(free, limits=cap)
    verified = check_support_profile(free, row, limits=cap)
    assert verified["status"] == "checked" and verified["minimum_weight"] is None
    assert not verified["supports"] and verified["k"] == n
    product = StabilizerCode(100, tuple(Pauli(0, 1 << i) for i in range(100)))
    failure = certify_support_profile(product)
    assert failure["status"] == "budget_exhausted" and failure["usage"]["words"] == 0
    assert check_support_profile(product, failure)["status"] == "no_evidence"


@pytest.mark.parametrize("key", ["words", "pairs", "steps"])
def test_comparison_work_is_cumulative(key):
    left, right = css(5, (3, 12)), css(5, (3, 6))
    proof = certify_support_comparison(left, right)
    read = check_support_comparison(left, right, proof)
    issued = replace(LIMITS, **{"max_"+key: proof["usage"][key]-1})
    checked = replace(LIMITS, **{"max_"+key: read["usage"][key]-1})
    for partial in (certify_support_comparison(left, right, limits=issued),
                    check_support_comparison(left, right, proof, limits=checked)):
        assert partial["status"] == "budget_exhausted"
        assert partial["left"] is partial["right"] is None


@pytest.mark.parametrize("mutate", [
    lambda r: r.update(scope="local_clifford"),
    lambda r: r.update(status="inequivalent"),
    lambda r: r.update(reason="intersection_histogram"),
    lambda r: r["usage"].update(steps=0),
    lambda r: r["usage"].update(pairs=False),
    lambda r: r["limits"].update(max_supports=0),
    lambda r: r["left"].update(k=True),
    lambda r: r["left"]["supports"].pop(),
    lambda r: r["right"]["supports"][0].__setitem__(1, True),
    lambda r: r["right"]["intersections"].append([1, 3]),
    lambda r: r["right"].update(source="0"*64),
])
def test_no_claim_after_a_forged_receipt(mutate):
    code = css(3, (3,), (3,))
    record = deepcopy(certify_support_comparison(code, code))
    mutate(record)
    out = check_support_comparison(code, code, record)
    assert out["status"] == "invalid_record" and out["result_status"] is None
    assert out["left"] is out["right"] is None
