from copy import deepcopy
from dataclasses import replace
import json

import pytest

from qeclang.algebra import BinaryMatrix
from qeclang.constructions import LiftedProduct
from qeclang.constructions.records import fingerprint
from qeclang.experiments import checked_score as score
from qeclang.experiments.assessment import AssessmentLimits
from qeclang.symbolic import GroupAlgebraElement, GroupAlgebraMatrix


def scalar(a=(0, 1), b=(0, 1), order=3):
    def seed(sites):
        word = GroupAlgebraElement.from_terms((order,), ((i,) for i in sites))
        return GroupAlgebraMatrix(((word,),), 1, (order,))
    return LiftedProduct(seed(a), seed(b))


def test_checked_rank_interval_locality_and_reinspection_without_producers(monkeypatch):
    lift = scalar()
    row = json.loads(json.dumps(score.evaluate_representative(lift), allow_nan=False))
    assert row["objective"] == [2, 2, -4, -4]
    assert row["pauli"] == dict(lower_bound=2, upper_bound=2, status="exact")
    assert row["exclusion_steps"] > 0

    def trap(*args, **kwargs):
        pytest.fail("reader invoked an evidence producer or Gaussian elimination")

    monkeypatch.setattr(score, "assess_css", trap)
    monkeypatch.setattr(LiftedProduct, "lower", trap)
    for op in ("rank", "solve", "rref", "row_basis", "nullspace", "contains"):
        monkeypatch.setattr(BinaryMatrix, op, trap)
    rechecked = score.inspect_representative(lift, row)
    assert (rechecked["reader_status"], rechecked["status"]) == ("checked", "scored")
    assert rechecked["objective"] == row["objective"]
    assert rechecked["reader_usage"]["rank_records_verified"] == 2
    assert rechecked["reader_usage"]["exclusion_verify_steps"] > 0
    assert rechecked["historical_exclusion_steps"] == row["exclusion_steps"]


def test_score_is_independent_of_unverified_assessment_summary(monkeypatch):
    assess = score.assess_css

    def poisoned(*args, **kwargs):
        result = assess(*args, **kwargs)
        result.update(k=555, rank_x=-99, pauli={"lower_bound": 500, "upper_bound": 800})
        return result

    monkeypatch.setattr(score, "assess_css", poisoned)
    row = score.evaluate_representative(scalar())
    assert row["objective"] == [2, 2, -4, -4]


def test_missing_evidence_never_promotes_claims():
    lift = scalar()
    row = score.evaluate_representative(lift)
    altered = [dict(row, objective=[2, 500, -4, -4]), dict(row, program=None),
               dict(row, pauli={"lower_bound": 1, "upper_bound": 2, "status": "bounded"}),
               dict(row, k=2.0), dict(row, run=5),
               dict(row, rank_certificates={"x": None, "z": None})]
    bad_rank = deepcopy(row)
    bad_rank["rank_certificates"]["z"]["claim"]["rank"] += 1
    altered.append(bad_rank)
    other = score.evaluate_representative(scalar([], []))
    # Both supplied replacements have internally consistent workflow hashes.
    altered.extend([dict(row, program=other["program"], run=other["run"]),
                    dict(other, representative=fingerprint(lift))])
    for case in altered:
        review = score.inspect_representative(lift, case)
        assert review["reader_status"] == "invalid_record"
        assert review["objective"] is None


def test_stopped_prefix_with_both_witnesses_cannot_rank():
    lift = scalar()
    defaults = AssessmentLimits()
    limits = replace(defaults, execution=replace(defaults.execution, max_exclusion_verify_steps=0))
    row = score.evaluate_representative(lift, limits=limits)
    assert row["run"]["status"] == "budget_exhausted"
    assert "witness_distance" in row["run"]["outputs"]
    assert row["k"] == 2 and row["status"] == "incomplete"
    assert row["objective"] is None and row["pauli"] is None
    assert score.inspect_representative(lift, row, limits=limits)["reader_status"] == "checked"
    forged = dict(row, objective=[2, 1, -4, -4], status="scored")
    assert score.inspect_representative(lift, forged)["reader_status"] == "invalid_record"


def test_finished_witness_baseline_can_rank_with_exhausted_producer():
    lift = scalar()
    row = score.evaluate_representative(lift, limits=AssessmentLimits(max_exclusion_steps=0))
    assert row["exclusion_steps"] == 0
    assert row["objective"] == [2, 1, -4, -4]
    assert score.inspect_representative(lift, row)["reader_status"] == "checked"


def test_zero_logicals_and_budgeted_assessments_remain_ineligible():
    cases = [(scalar([0], []), {}, "no_logicals", 0),
             (scalar(), {"limits": AssessmentLimits(max_rank_rows=1)}, "budget_exhausted", None),
             (scalar(), {"limits": AssessmentLimits(max_basis_bits=0)}, "incomplete", 2),
             (scalar(), {"limits": AssessmentLimits(max_axis=1)}, "budget_exhausted", None),
             (scalar(), {"max_lift_comparison_units": 1}, "budget_exhausted", None)]
    for lift, options, status, k in cases:
        row = score.evaluate_representative(lift, **options)
        review = score.inspect_representative(lift, row, **options)
        assert row["status"] == status and review["status"] == status
        assert review["reader_status"] == "checked" and review["k"] == k
        assert row["objective"] is None and review["pauli"] is None


def test_independent_read_budgets_and_compact_producer_refusal():
    lift = scalar()
    defaults = AssessmentLimits()
    row = score.evaluate_representative(lift)
    reader = defaults.inspection
    small = replace(defaults, inspection=replace(reader, record=replace(reader.record, max_bytes=1200)))
    rejected = score.inspect_representative(lift, row, limits=small)
    assert rejected["reader_status"] == "budget_exhausted" and rejected["objective"] is None
    compact = score.evaluate_representative(lift, limits=small)
    assert compact["status"] == "budget_exhausted" and compact["objective"] is None
    assert compact["exclusion_steps"] == row["exclusion_steps"]
    assert score.inspect_representative(lift, compact, limits=small)["reader_status"] == "checked"
    tiny = replace(defaults, inspection=replace(reader, max_exclusion_verify_steps=0))
    assert score.inspect_representative(lift, row, limits=tiny)["reader_status"] == "budget_exhausted"
    for cap in ("max_rank_bits", "max_rank_rows", "max_axis"):
        review = score.inspect_representative(lift, row, limits=replace(defaults, **{cap: 0}))
        assert review["reader_status"] == "budget_exhausted" and review["objective"] is None


def test_zero_proof_admission_retains_only_bounded_accounting():
    lift = scalar()
    reader = AssessmentLimits().inspection
    zero = replace(reader.record, max_bytes=0, max_payload_items=0, max_integer_bits=0)
    limits = AssessmentLimits(inspection=replace(reader, record=zero))
    row = score.evaluate_representative(lift, limits=limits)
    assert row["status"] == "budget_exhausted" and row["source"] is None
    assert row["exclusion_steps"] > 0
    review = score.inspect_representative(lift, row, limits=limits)
    assert review["reader_status"] == "checked" and review["objective"] is None
    for injected in (dict(row, k=3), dict(row, reason="z" * 3000), dict(row, program={})):
        assert score.inspect_representative(lift, injected, limits=limits)["reader_status"] == "budget_exhausted"


def test_history_checks_hard_bounds_independently_of_valid_math():
    lift = scalar((0, 1), (0, 2), order=5)
    defaults = AssessmentLimits()
    row = score.evaluate_representative(lift)
    review = score.inspect_representative(lift, row)
    assert review["status"] == "scored" and row["pauli"]["lower_bound"] >= 3

    def verify(limits, comparison=1_000_000):
        score.check_historical_policy(lift, row, limits=limits, max_lift_comparison_units=comparison,
                                      reader_usage=review["reader_usage"])

    verify(defaults)
    with pytest.raises(ValueError):
        verify(defaults, comparison=0)
    inspector = defaults.inspection
    failures = [replace(defaults, **{field: 0}) for field in
                ("max_axis", "max_matrix_bits", "max_rank_bits", "max_rank_rows", "max_basis_bits",
                 "max_exclusion_bits", "max_exclusion_steps")]
    failures += [replace(defaults, exclusion_method="syndrome_branch"), replace(defaults, exclusion_through=1),
                 replace(defaults, execution=replace(defaults.execution, max_witness_imports=1)),
                 replace(defaults, inspection=replace(inspector, max_certificates=0)),
                 replace(defaults, inspection=replace(inspector, max_exclusion_verify_steps=0)),
                 replace(defaults, inspection=replace(inspector, artifacts=replace(inspector.artifacts, max_bytes=128))),
                 replace(defaults, inspection=replace(inspector, record=replace(inspector.record, max_bytes=128)))]
    for limit in failures:
        with pytest.raises(ValueError):
            verify(limit)


def test_history_preserves_legitimate_stops_and_witness_baselines():
    lift = scalar()
    defaults = AssessmentLimits()
    cases = [(lift, defaults), (scalar([0], [0]), defaults),
             (lift, replace(defaults, max_rank_rows=0)), (lift, replace(defaults, max_basis_bits=0)),
             (lift, replace(defaults, max_exclusion_steps=0)),
             (lift, replace(defaults, execution=replace(defaults.execution, max_axis=0))),
             (lift, replace(defaults, execution=replace(defaults.execution, max_exclusion_verify_steps=0))),
             (lift, replace(defaults, inspection=replace(defaults.inspection, max_certificates=0))),
             (lift, replace(defaults, exclusion_method="syndrome_branch"))]
    for construction, policy in cases:
        row = score.evaluate_representative(construction, limits=policy)
        review = score.inspect_representative(construction, row)
        assert review["reader_status"] == "checked"
        score.check_historical_policy(construction, row, limits=policy, max_lift_comparison_units=1_000_000,
                                      reader_usage=review["reader_usage"])


def test_history_rejects_forged_spend_even_when_math_rechecks():
    lift = scalar()
    defaults = AssessmentLimits()
    row = score.evaluate_representative(lift)
    for edit in ("producer", "ledger", "step", "policy", "bytes"):
        bad = deepcopy(row)
        if edit == "producer":
            bad["exclusion_steps"] = 0
        elif edit == "step":
            bad["run"]["trace"][0]["spent"]["witness_imports"] += 1
        elif edit == "ledger":
            bad["run"]["ledger"]["used"]["exclusion_verify_steps"] = 0
        elif edit == "policy":
            bad["run"]["ledger"]["limits"]["max_axis"] += 1
        else:
            bad["run"]["trace"][0]["spent"]["artifact_bytes"] += 1
            bad["run"]["ledger"]["used"]["artifact_bytes"] += 1
        review = score.inspect_representative(lift, bad)
        assert review["reader_status"] == "checked" and review["objective"] == row["objective"]
        with pytest.raises(ValueError):
            score.check_historical_policy(lift, bad, limits=defaults, max_lift_comparison_units=1_000_000,
                                          reader_usage=review["reader_usage"])
