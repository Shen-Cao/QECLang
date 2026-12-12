"""Check the classical annihilator identity and the scope of target rejection."""
from dataclasses import replace

import pytest

from qeclang.algebra.polynomial import poly_mod, poly_mul
from qeclang.analysis.divisor_bound import (
    DivisorBoundLimits, certify_divisor_bound, check_divisor_bound, producer,
)
from qeclang.constructions.cyclic_domain import CyclicDivisorSpec, index


A2 = CyclicDivisorSpec(63, 0x7c39, 5, 5)
PERIOD = CyclicDivisorSpec(6, 0x1b, 4, 4)
CAPS = DivisorBoundLimits()


def test_complete_small_scan_matches_literal_minimum_in_the_classical_ideal():
    for order in range(1, 10):
        modulus = (1 << order) | 1
        for divisor in range(3, modulus+1, 2):
            if poly_mod(modulus, divisor):
                continue
            spec = CyclicDivisorSpec(order, divisor, min(order, 3), min(order, 3))
            proof = certify_divisor_bound(spec)
            d = int(proof["effective_divisor"], 16)
            minimum = min(x.bit_count() for x in range(1, 1 << order)
                          if not poly_mod(poly_mul(d, x), modulus))
            assert proof["upper_bound"] == minimum
            assert check_divisor_bound(spec, proof)["status"] == "checked"


def test_no_index_and_no_gray_enumeration_for_binomial_divisor(monkeypatch):
    def forbidden(*args):
        pytest.fail("unnecessary candidate enumeration")

    monkeypatch.setattr(index, "_table", forbidden)
    monkeypatch.setattr(producer, "set_bits", forbidden)
    spec = CyclicDivisorSpec(450, (1 << 25) + 1, 4, 4)
    proof = certify_divisor_bound(spec, target=18)
    assert proof["method"] == "cofactor" and proof["candidates"] == 0
    assert proof["upper_bound"] == 18 and proof["verdict"] == "unresolved"
    assert check_divisor_bound(spec, proof, target=18)["status"] == "checked"
    assert check_divisor_bound(spec, proof, target=19)["status"] == "invalid_record"


def test_short_period_and_forced_parity_are_distinct_from_empty_seed():
    row = certify_divisor_bound(PERIOD, target=3)
    assert (row["method"], row["word"], row["multiplier"], row["verdict"]) == (
        "period", "0x9", "0x3", "ruled_out")
    strengthened = CyclicDivisorSpec(6, 7, 4, 4)
    assert certify_divisor_bound(strengthened)["effective_divisor"] == "0x9"
    for weight in (2, 3):
        constrained = CyclicDivisorSpec(7, 1, weight, 2)
        actual = certify_divisor_bound(constrained)
        if weight == 2:
            assert actual["effective_divisor"] == "0x3" and actual["upper_bound"] == 7
        else:
            assert actual["status"] == "unavailable"
            assert check_divisor_bound(constrained, actual)["status"] == "no_evidence"
        empty = replace(constrained, weight_b=0)
        assert certify_divisor_bound(empty, target=2)["verdict"] == "ruled_out"


def test_gray_threshold_stops_and_independent_identity_check(monkeypatch):
    initial = certify_divisor_bound(A2, limits=replace(CAPS, max_candidates=0))
    assert initial["upper_bound"] == 30 and initial["reason"]
    short = certify_divisor_bound(A2, target=23)
    assert short["method"] == "gray" and short["candidates"] == 10 and short["upper_bound"] == 22
    assert short["verdict"] == "ruled_out"
    full = certify_divisor_bound(A2)
    assert full["candidates"] == 8191 and full["upper_bound"] == 22

    def forbidden(*args):
        pytest.fail("reader called the search algorithm")

    monkeypatch.setattr(producer, "_search", forbidden)
    monkeypatch.setattr(producer, "poly_divmod", forbidden)
    for proof in (initial, short, full):
        read = check_divisor_bound(A2, proof, limits=replace(CAPS, max_candidates=0))
        assert read["status"] == "checked" and read["candidates"] == 0
        small = check_divisor_bound(A2, proof, limits=replace(CAPS, max_steps=read["steps"]-1))
        assert small["status"] == "budget_exhausted" and small["upper_bound"] is None


def test_all_stops_before_gray_target_preserve_only_attained_words():
    end = certify_divisor_bound(A2, target=23)["steps"]
    values = set()
    for cap in range(end+1):
        row = certify_divisor_bound(A2, target=23, limits=replace(CAPS, max_steps=cap))
        assert row["steps"] <= cap
        read = check_divisor_bound(A2, row)
        if row["status"] == "budget_exhausted":
            assert read["status"] == "no_evidence" and read["upper_bound"] is None
        else:
            assert read["status"] == "checked" and read["upper_bound"] == row["upper_bound"]
            values.add(read["upper_bound"])
    assert max(values) == 30 and min(values) == 22


@pytest.mark.parametrize("field,wrong", [
    ("scope", "all"), ("upper_bound", True), ("upper_bound", 1), ("word", "0x1"),
    ("multiplier", "0x0"), ("multiplier", "0x100000000"), ("candidates", 1),
    ("steps", 0), ("verdict", "unresolved"), ("target", 22), ("effective_divisor", "0x1"),
    ("method", "period"), ("status", "unavailable"),
])
def test_wrong_conditional_claim_releases_no_evidence(field, wrong):
    row = certify_divisor_bound(A2, target=23)
    review = check_divisor_bound(A2, {**row, field: wrong})
    assert review["status"] == "invalid_record" and review["upper_bound"] is review["word"] is None
