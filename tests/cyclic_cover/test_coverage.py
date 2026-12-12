"""The maximum needs a valid ceiling for every unseen or unresolved member."""
from copy import deepcopy
from dataclasses import replace

import pytest

from qeclang.constructions.cyclic_cover import cover_cyclic_domain
from qeclang.constructions.cyclic_domain import CyclicDivisorSpec
from qeclang.experiments.domain_coverage import (
    CoverageLimits, CoverageReaderLimits, check_domain_coverage, evaluate_domain_coverage,
    producer,
)
from qeclang.workflow.json_input import measure_json_data


ORDER_FIVE = CyclicDivisorSpec(5, 3, 2, 2)
MIXED = CyclicDivisorSpec(6, 1, 3, 3)
ASYMMETRIC = CyclicDivisorSpec(6, 3, 2, 4)
POLICY = CoverageLimits()
READER = CoverageReaderLimits()


def _inspect(spec, row):
    review = check_domain_coverage(spec, row)
    assert review["status"] == "checked", review
    assert review["result_status"] == row["status"]
    assert review["size"] == sum(review[k] for k in (
        "unassessed_members", "zero_members", "exact_members", "bounded_members"))
    assert review["exact_members"] == sum(review["histogram"].values())
    return review


def test_mixed_dimension_without_a_forced_factor():
    row = evaluate_domain_coverage(MIXED)
    assert row["bound"] is None
    review = _inspect(MIXED, row)
    assert review["maximum"] == 2 and review["histogram"] == {"2": 16}
    assert review["zero_members"] == 84
    partial = evaluate_domain_coverage(MIXED, limits=replace(POLICY, max_evaluations=1))
    report = _inspect(MIXED, partial)
    assert report["unassessed_members"] > 0
    assert report["upper_bound"] == 2*MIXED.order and report["maximum"] is None


def test_complete_cover_is_independent_of_assessment_completeness(monkeypatch):
    cover = cover_cyclic_domain(ORDER_FIVE)

    def forbid(*args, **kwargs):
        pytest.fail("attempted cover discovery or fresh portfolio search")

    monkeypatch.setattr(producer, "cover_cyclic_domain", forbid)
    result = evaluate_domain_coverage(ORDER_FIVE, cover=cover)
    assert result["cover"] == cover and result["cover"] is not cover
    first, second = result["assessments"]
    cut = replace(POLICY, max_total_steps=first["steps"])
    stopped = evaluate_domain_coverage(ORDER_FIVE, cover=cover, limits=cut)
    assert stopped["complete"] and stopped["evaluated_groups"] == 1
    assert stopped["lower_bound"] == 2 and stopped["upper_bound"] == 5
    assert result["production_steps"] == first["steps"] + second["steps"]
    monkeypatch.setattr(producer, "certify_cyclic_portfolio", forbid)
    assert _inspect(ORDER_FIVE, result)["maximum"] == 3
    assert _inspect(ORDER_FIVE, stopped)["maximum"] is None


def test_matching_common_ceiling_can_certify_maximum_before_complete_mapping():
    spec = CyclicDivisorSpec(8, 0x11, 2, 4)
    prefix = replace(POLICY.cover, max_members=1)
    row = evaluate_domain_coverage(spec, limits=replace(POLICY, cover=prefix))
    checked = _inspect(spec, row)
    assert checked["maximum"] == 2 and checked["exact_members"] == 1
    assert not checked["complete"] and checked["unassessed_members"] == 2


def test_later_verification_refusal_and_wire_limit_preserve_prior_evidence():
    full = evaluate_domain_coverage(ORDER_FIVE)
    usage = full["reader_usage"]["workflow"]
    cap = usage["lift_comparison_units"] - 1
    policy = replace(READER, inspection=replace(READER.inspection, max_lift_comparison_units=cap))
    limited = evaluate_domain_coverage(ORDER_FIVE, limits=replace(POLICY, reader=policy))
    assert limited["assessments"][-1]["receipt"] is None
    assert _inspect(ORDER_FIVE, limited)["unassessed_members"] == 8
    denied = check_domain_coverage(ORDER_FIVE, full, limits=policy)
    assert denied["status"] == "budget_exhausted" and denied["maximum"] is None
    truncated = replace(READER, wire=replace(READER.wire, max_bytes=measure_json_data(full, limits=READER.wire) - 128))
    row = evaluate_domain_coverage(ORDER_FIVE, limits=replace(POLICY, reader=truncated))
    assert row["production_steps"] == full["production_steps"]
    assert _inspect(ORDER_FIVE, row)["exact_members"] == 8


def test_unsupported_physical_verification_does_not_promote_a_bounded_member():
    limits = replace(POLICY, portfolio=replace(POLICY.portfolio, max_layer_steps=0, max_probes=0,
                     max_orbit_work=0, physical=replace(POLICY.portfolio.physical, max_axis=0)))
    result = evaluate_domain_coverage(ASYMMETRIC, limits=limits)
    review = _inspect(ASYMMETRIC, result)
    assert review["complete"] and not review["unassessed_members"]
    assert review["bounded_members"] > 0 and review["maximum"] is None
    assert review["lower_bound"] <= 4 <= review["upper_bound"]


@pytest.mark.parametrize("edit", [
    lambda r: r.update(best_index=True), lambda r: r.update(maximum=4),
    lambda r: r.update(production_steps=0), lambda r: r.update(complete=1),
    lambda r: r["histogram"].update({"3": 16}), lambda r: r["reader_usage"]["workflow"].clear(),
    lambda r: r["assessments"].reverse(), lambda r: r["assessments"].pop(),
    lambda r: r["assessments"][1].update(allowance=0),
    lambda r: r["cover"]["groups"][1]["maps"].pop(),
    lambda r: r["assessments"][0]["receipt"].update(distance=1),
])
def test_false_transport_or_coverage_releases_no_global_claim(edit):
    row = deepcopy(evaluate_domain_coverage(ORDER_FIVE))
    edit(row)
    check = check_domain_coverage(ORDER_FIVE, row)
    assert check["status"] == "invalid_record", check
    assert check["maximum"] is check["histogram"] is check["best_index"] is None
