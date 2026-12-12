from copy import deepcopy
from dataclasses import replace
import json

import pytest

from qeclang.analysis.cyclic_quotient import certify_cyclic_quotient, chart, residual
from qeclang.analysis.cyclic_quotient.low_weight import (
    CyclicLowWeightLimits, certify_cyclic_low_weight, check_cyclic_low_weight, producer,
)
from qeclang.constructions import LiftedProduct
from qeclang.symbolic import GroupAlgebraElement, GroupAlgebraMatrix


A2 = 63, (0, 41, 47, 49, 62), (0, 3, 13, 20, 42)
PAIR = 6, (0, 2, 3, 5), (0, 1)
TRIPLE = 12, (0, 1, 4, 9), (0, 1, 2)
WINNER = 5, (0, 2), (1, 2)
LIMITS = CyclicLowWeightLimits()


def build(spec):
    order, a, b = spec

    def matrix(terms):
        element = GroupAlgebraElement.from_terms((order,), [(i,) for i in terms])
        return GroupAlgebraMatrix(((element,),), 1, (order,))

    lift = LiftedProduct(matrix(a), matrix(b))
    return lift, certify_cyclic_quotient(lift)["certificate"]


@pytest.mark.parametrize("spec,expected", [
    ((1, (), ()), (2, 1, 1)),
    ((7, (), (0, 1)), (2, 1, 1)),
    ((7, (2,), ()), (0, None, None)),
    ((5, (0, 1), (1, 2)), (2, 2, 2)),
    ((6, (0, 1, 3, 4), (0, 3)), (6, 2, 2)),
    (PAIR, (2, 3, 3)),
    (TRIPLE, (4, 4, 5)),
    (WINNER, (2, 3, 3)),
    (A2, (28, 4, 20)),
])
def test_independent_reader(spec, expected, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("unexpected producer, solver or binary expansion")

    lift, certificate = build(spec)
    for obj, name in ((LiftedProduct, "lower"), (LiftedProduct, "symbolic_checks"),
                      (chart, "poly_gcd"), (chart, "_produce_sector")):
        monkeypatch.setattr(obj, name, refuse)
    row = certify_cyclic_low_weight(lift, certificate)
    assert (row["k"], row["lower_bound"], row["upper_bound"]) == expected
    assert row["distance"] == (expected[1] if expected[1] == expected[2] else None)
    assert len(row["proof"]["layers"]) == row["excluded_through"]
    monkeypatch.setattr(producer, "representatives", refuse)
    monkeypatch.setattr(residual, "_extract", refuse)
    read = check_cyclic_low_weight(lift, json.loads(json.dumps(row)))
    assert read["status"] == "checked"
    assert all(read[k] == row[k] for k in ("source", "k", "rank_x", "rank_z", "through",
                                            "distance", "lower_bound", "upper_bound", "excluded_through"))


@pytest.mark.parametrize("spec", [PAIR, TRIPLE, WINNER, A2])
def test_every_stopped_prefix_remains_sound(spec):
    lift, certificate = build(spec)
    row = certify_cyclic_low_weight(lift, certificate)
    full = check_cyclic_low_weight(lift, row)
    for steps in range(row["steps"] + 1):
        partial = certify_cyclic_low_weight(lift, certificate, limits=replace(LIMITS, max_steps=steps))
        read = check_cyclic_low_weight(lift, partial)
        assert read["status"] == "checked" and partial["steps"] <= steps
        assert read["lower_bound"] <= full["lower_bound"] <= full["upper_bound"] <= read["upper_bound"]
        assert partial["excluded_through"] == read["excluded_through"]
        if steps == row["steps"]:
            assert read == full
    for steps in range(full["steps"] + 1):
        read = check_cyclic_low_weight(lift, row, limits=replace(LIMITS, max_steps=steps))
        assert read["steps"] <= steps and read["k"] == full["k"]
        assert read["status"] == ("checked" if steps == full["steps"] else "budget_exhausted")
        assert read["lower_bound"] <= full["lower_bound"] <= full["upper_bound"] <= read["upper_bound"]
        assert read["distance"] in (None, full["distance"])


@pytest.mark.parametrize("edit", [
    lambda r: r.update(schema="other"), lambda r: r.update(source="0"*64),
    lambda r: r.update(k=True), lambda r: r.update(distance=True),
    lambda r: r.update(through=1), lambda r: r.update(excluded_through=False),
    lambda r: r.update(steps=True), lambda r: r.update(chart_steps=2**63),
    lambda r: r.update(steps=0), lambda r: r.update(chart_steps=0),
    lambda r: r["limits"].update(max_steps=0), lambda r: r["limits"].update(max_obligations=0),
    lambda r: r["limits"]["quotient"].update(max_order=1),
    lambda r: r["proof"].update(extra=1), lambda r: r["proof"]["layers"].pop(),
    lambda r: r["proof"]["witness"].update(multiplier="0x0"),
    lambda r: r["proof"]["witness"].update(multiplier="0x20"),
    lambda r: r["proof"]["witness"].update(coordinates=["0x10000", "0x0"]),
    lambda r: r["proof"]["witness"].update(coordinates=["0x0", "0x0"]),
    lambda r: r["proof"]["witness"].update(sites=[0, 1, 2]),
    lambda r: r["proof"]["witness"].update(sites=[False, 2, 6]),
    lambda r: r["proof"]["witness"].update(sites=[0, 0, 6]),
    lambda r: r["proof"]["witness"].update(sites=[0, 2, 10**100]),
])
def test_forged_witness_receipts_release_no_claim(edit):
    lift, certificate = build(WINNER)
    row = certify_cyclic_low_weight(lift, certificate)
    edit(row)
    read = check_cyclic_low_weight(lift, row)
    assert read["status"] == "invalid_record"
    assert all(read[k] is None for k in ("k", "distance", "upper_bound", "lower_bound", "source"))


def test_stabilizer_cannot_replace_nonzero_witness_or_vanish_from_layer():
    lift, certificate = build(PAIR)
    row = certify_cyclic_low_weight(lift, certificate)
    saved = deepcopy(row)
    pair, = row["proof"]["layers"].pop()
    assert pair == {"sites": [0, 3], "multiplier": "0x7"}
    row.update(excluded_through=1, lower_bound=2, upper_bound=2, distance=2)
    row["proof"]["witness"] = {**pair, "coordinates": ["0x0", "0x0"]}
    assert check_cyclic_low_weight(lift, row)["status"] == "invalid_record"
    saved["proof"]["layers"][1][0]["multiplier"] = "0x40"
    assert check_cyclic_low_weight(lift, saved)["status"] == "invalid_record"
    saved["proof"]["layers"][1].clear()
    assert check_cyclic_low_weight(lift, saved)["status"] == "invalid_record"


def test_preflight_and_limits():
    lift, chart = build(A2)
    for through in (0, 4, True, [], "3"):
        refused = certify_cyclic_low_weight(lift, chart, through=through)
        assert refused["status"] == "invalid_record"
        assert check_cyclic_low_weight(lift, refused)["status"] == "no_evidence"
    with pytest.raises(TypeError):
        CyclicLowWeightLimits(quotient={})
    for cap in (-1, 2**63, False, 3.5):
        with pytest.raises(ValueError):
            CyclicLowWeightLimits(max_obligations=cap)
    small = replace(LIMITS, quotient=replace(LIMITS.quotient, max_order=62))
    refused = certify_cyclic_low_weight(lift, chart, limits=small)
    assert refused["status"] == "budget_exhausted" and refused["proof"] is None
    assert check_cyclic_low_weight(lift, refused)["status"] == "no_evidence"
    row = certify_cyclic_low_weight(lift, chart)
    read = check_cyclic_low_weight(lift, row, limits=small)
    assert read["status"] == "budget_exhausted" and read["k"] is read["distance"] is None
