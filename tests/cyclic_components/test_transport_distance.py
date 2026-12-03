from copy import deepcopy
from dataclasses import replace

import pytest

from qeclang.analysis.component_distance import (
    ComponentDistanceLimits, certify_component_distance, check_component_distance, transport_component_distance,
)
from qeclang.analysis.component_distance import child as engine
from qeclang.constructions.cyclic_components import factor_cyclic_components
from qeclang.constructions.lifted import LiftedProduct
from qeclang.experiments.study import _candidate


def orbit_parent(copies, a0=0, b0=0):
    return _candidate([a0+copies*i for i in (0, 13, 14)], [b0+copies*i for i in (0, 1, 3, 4)], 15*copies)


def trap(*args, **kwargs):
    raise AssertionError("unexpected physical expansion or child evidence production")


def test_transport_reuses_one_verified_child_for_giant_shifted_parent(monkeypatch):
    first = certify_component_distance(orbit_parent(4, 1, 2))
    assert (first["status"], first["n"], first["k"], first["distance"]) == ("exact", 120, 16, 3)
    copies = 1 << 1024
    parent = orbit_parent(copies, 43, 97)
    factor = factor_cyclic_components(parent)["certificate"]
    monkeypatch.setattr(LiftedProduct, "lower", trap)
    monkeypatch.setattr(LiftedProduct, "sparse_checks", trap)
    for name in ("certify_binomial_distance", "certify_cyclic_distance", "certify_cyclic_quotient"):
        monkeypatch.setattr(engine, name, trap)
    receipt = transport_component_distance(parent, factor, first["child_evidence"])
    assert receipt["usage"]["chart_steps"] == receipt["usage"]["factor_production_steps"] == 0
    assert receipt["usage"]["orbit"] is None and receipt["usage"]["verification"]["orbit"]["orbit_steps"] > 0
    review = check_component_distance(parent, receipt)
    assert (review["status"], review["n"], review["k"], review["d_z"], review["d_x"]) == (
        "checked", 30*copies, 4*copies, 3, 3)
    assert review["rank_x"] == review["rank_z"] == 13*copies
    first["child_evidence"]["chart"]["claim"]["k"] = 123
    assert check_component_distance(parent, receipt)["status"] == "checked"


@pytest.mark.parametrize("sizes,expected", [
    (([], [], 17), ("analytic", "exact", 34, 1)),
    (([3], [0, 2, 4], 7), ("analytic", "no_logicals", 0, None)),
    (([], [0, 1], 7), ("orbit", "exact", 2, 1)),
    (([0, 1], [0, 5], 13), ("binomial", "exact", 2, 5)),
])
def test_backend_rules_and_zero_dimension(sizes, expected):
    lift = _candidate(*sizes)
    row = certify_component_distance(lift)
    assert (row["backend"], row["status"], row["k"], row["distance"]) == expected
    assert check_component_distance(lift, row)["status"] == "checked"


def test_chart_only_interval_and_factor_only_refusal():
    base = ComponentDistanceLimits()
    parent = orbit_parent(4, 1, 2)
    policy = replace(base, orbit=replace(base.orbit, max_algebra_steps=0))
    chart_only = certify_component_distance(parent, limits=policy)
    assert chart_only["child_evidence"]["chart"] and chart_only["child_evidence"]["proof"] is None
    assert (chart_only["status"], chart_only["lower_bound"], chart_only["upper_bound"]) == ("bounded", 2, 3)
    assert check_component_distance(parent, chart_only)["status"] == "checked"
    tiny = replace(base.orbit.trellis.quotient, max_order=14)
    cap = replace(base, orbit=replace(base.orbit, trellis=replace(base.orbit.trellis, quotient=tiny)))
    factor_only = certify_component_distance(parent, limits=cap)
    assert (factor_only["status"], factor_only["evidence"], factor_only["n"]) == ("budget_exhausted", "factor_only", 120)
    checked = check_component_distance(parent, factor_only)
    assert checked["status"] == "checked" and checked["k"] is None and checked["distance"] is None
    verified = check_component_distance(parent, certify_component_distance(parent), limits=policy)
    assert verified["status"] == "budget_exhausted" and verified["k"] == 16
    assert (verified["lower_bound"], verified["upper_bound"]) == (2, 3)


@pytest.mark.parametrize("change", [
    lambda r: r.update(distance=False), lambda r: r.update(lower_bound=4),
    lambda r: r["child_claim"].update(k=0), lambda r: r.update(copies=1),
    lambda r: r["child_evidence"].update(source="0"*64),
    lambda r: r["child_evidence"]["proof"].update(covered_labels=0),
    lambda r: r["factor_certificate"].update(origin_b=0),
])
def test_altered_source_or_distance_cannot_verify(change):
    parent = orbit_parent(4, 1, 2)
    row = deepcopy(certify_component_distance(parent))
    change(row)
    reviewed = check_component_distance(parent, row)
    assert reviewed["status"] == "invalid_record" and reviewed["distance"] is None


def test_unavailable_explicit_backend_and_refused_parent():
    parent = orbit_parent(1)
    forced = certify_component_distance(parent, backend="binomial")
    assert forced["status"] == "unsupported" and forced["evidence"] == "factor_only"
    base = ComponentDistanceLimits()
    small = replace(base, factor=replace(base.factor, max_steps=0))
    refused = certify_component_distance(parent, limits=small)
    assert refused["status"] == "budget_exhausted" and refused["evidence"] is None
    assert check_component_distance(parent, refused)["status"] == "no_evidence"


def test_nonzero_columns_can_settle_distance_without_covering_the_logical_space():
    lift = _candidate([0, 1, 2], [0, 1, 2], 3)
    base = ComponentDistanceLimits()
    cap = replace(base, orbit=replace(base.orbit, max_orbits=0))
    row = certify_component_distance(lift, backend="quotient", limits=cap)
    orbital = row["child_evidence"]["proof"]
    assert orbital["lower_bound"] == 1 and orbital["upper_bound"] == 2 and not orbital["coverage_complete"]
    assert row["status"] == "exact" and row["d_x"] == row["d_z"] == 2
    assert check_component_distance(lift, row)["distance"] == 2


def test_rejected_caps_and_detached_orbit_source_under_tight_reader_limits():
    lift = orbit_parent(1)
    row = certify_component_distance(lift)
    base = ComponentDistanceLimits()
    reduced = replace(base, orbit=replace(base.orbit, max_algebra_steps=0))
    bad_cost = deepcopy(row)
    bad_cost["limits"]["factor"]["max_steps"] = 0
    assert check_component_distance(lift, bad_cost)["status"] == "invalid_record"
    detached = deepcopy(row)
    detached["child_evidence"]["proof"]["source"] = "a"*64
    assert check_component_distance(lift, detached, limits=reduced)["status"] == "invalid_record"
    wrong_parent = deepcopy(row)
    wrong_parent["rank_x"] = 0
    assert check_component_distance(lift, wrong_parent, limits=reduced)["status"] == "invalid_record"


def test_late_orbit_refusal_can_retain_a_stronger_raw_physical_winner(monkeypatch):
    lift = _candidate([0, 1], [0, 1], 3)
    row = certify_component_distance(lift, backend="orbit")
    limits = ComponentDistanceLimits()
    limited = replace(limits, orbit=replace(limits.orbit, max_orbit_steps=0))
    review = check_component_distance(lift, row, limits=limited)
    assert review["status"] == "budget_exhausted" and review["upper_bound"] == 2
    monkeypatch.setattr(engine, "certify_cyclic_distance", trap)
    reused = transport_component_distance(lift, row["factor_certificate"], row["child_evidence"], limits=limited)
    assert reused["status"] == "exact" and reused["distance"] == 2
    short = reused["child_evidence"]["proof"]
    assert short["schema"] == engine.UPPER_SCHEMA and short["weight"] == 2
    assert check_component_distance(lift, reused, limits=limited)["status"] == "checked"
    short["weight"] = 1
    assert check_component_distance(lift, reused)["status"] == "invalid_record"
