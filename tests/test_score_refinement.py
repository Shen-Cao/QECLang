from copy import deepcopy
from dataclasses import replace
import json

import pytest

from qeclang.algebra import BinaryMatrix
from qeclang.constructions import LiftedProduct
from qeclang.constructions.records import digest
from qeclang.experiments import score_refinement as refinement
from qeclang.experiments.assessment import AssessmentLimits
from qeclang.experiments.checked_score import evaluate_representative
from qeclang.symbolic import GroupAlgebraElement as G, GroupAlgebraMatrix as M


def bicycle(order=5, second=2, *, policy=None):
    def seed(offset):
        return M(((G.from_terms((order,), ((0,), (offset,))),),), 1, (order,))
    lift = LiftedProduct(seed(1), seed(second))
    limits = policy or AssessmentLimits(max_exclusion_steps=0)
    return lift, evaluate_representative(lift, limits=limits)


def test_threshold_excludes_both_sectors_and_receipt_rechecks_without_any_producer(monkeypatch):
    lift, score = bicycle()
    before = deepcopy(score)

    def trap(*args, **kwargs):
        pytest.fail("threshold call regenerated rank, basis or physical presentation")

    for key in ("rank", "solve", "nullspace", "row_basis", "rref"):
        monkeypatch.setattr(BinaryMatrix, key, trap)
    monkeypatch.setattr(LiftedProduct, "lower", trap)
    receipt = refinement.refine_representative(lift, score, threshold=2)
    assert before == score
    assert receipt["predicate"] == "above" and receipt["evidence_origin"] == "refinement"
    assert receipt["objective"] == [2, 3, -4, -4]
    assert receipt["result"]["pauli"] == {"lower_bound": 3, "upper_bound": 3}
    assert [a["status"] for a in receipt["attempts"]] == ["excluded", "excluded"]
    assert sum(a["steps"] for a in receipt["attempts"]) == receipt["exclusion_steps"]
    assert receipt["reader_usage"]["rank_records_verified"] == 2
    assert receipt["historical_exclusion_steps"] == 0
    for name in ("execute", "certify_low_weight", "certify_syndrome_branch"):
        monkeypatch.setattr(refinement, name, trap)
    restored = json.loads(json.dumps(receipt, allow_nan=False))
    review = refinement.inspect_refinement(lift, score, restored)
    assert review["reader_status"] == "checked" and review["objective"] == receipt["objective"]
    assert review["reader_usage"] == receipt["reader_usage"]


def test_equal_endpoint_is_decisive_and_zero_is_trivial(monkeypatch):
    lift, score = bicycle()

    def trap(*args, **kwargs):
        pytest.fail("decided threshold triggered new work")

    monkeypatch.setattr(refinement, "_produce", trap)
    for t, label in ((3, "at_or_below"), (0, "above"), (100, "at_or_below")):
        r = refinement.refine_representative(lift, score, threshold=t)
        assert r["attempts"] == [] and r["predicate"] == label
        assert r["result"] == r["baseline"] and r["evidence_origin"] == "baseline"
        assert refinement.inspect_refinement(lift, score, r)["reader_status"] == "checked"
    for invalid in (True, -1, 2.5):
        with pytest.raises(ValueError):
            refinement.refine_representative(lift, score, threshold=invalid)


@pytest.mark.parametrize("method", ["syndrome_classes", "syndrome_branch"])
def test_weight_four_counterexample_resolves_tie_without_a_second_sector(method):
    lift, score = bicycle(13, 4, policy=AssessmentLimits(exclusion_through=3))
    assert (score["pauli"]["lower_bound"], score["pauli"]["upper_bound"]) == (4, 5)
    r = refinement.refine_representative(lift, score, threshold=4,
                                         limits=AssessmentLimits(exclusion_through=4, exclusion_method=method))
    assert r["attempts"][0]["status"] == "found" and len(r["attempts"]) == 1
    assert r["result"]["pauli"] == dict(lower_bound=4, upper_bound=4)
    assert r["predicate"] == "at_or_below" and r["historical_exclusion_steps"] > 0
    assert refinement.inspect_refinement(lift, score, r)["predicate"] == "at_or_below"


def test_partial_sector_strengthening_survives_aggregate_quota_and_depth_cap():
    lift, score = bicycle()
    complete = refinement.refine_representative(lift, score, threshold=2)
    exactly_one = complete["attempts"][0]["steps"]
    r = refinement.refine_representative(lift, score, threshold=2,
                                         limits=AssessmentLimits(max_exclusion_steps=exactly_one))
    assert r["attempts"][1]["step_allowance"] == 0
    assert r["result"]["x"]["lower_bound"] == 3 and r["result"]["z"]["lower_bound"] == 1
    assert r["predicate"] == "unresolved" and r["objective"] == score["objective"]
    # Construct an ordinary finite scoring record from these asymmetric premises.
    asymmetric = dict(score, program=r["program"], run=r["run"])
    again = refinement.refine_representative(lift, asymmetric, threshold=2)
    assert [a["status"] for a in again["attempts"]] == ["already_excluded", "excluded"]
    assert again["predicate"] == "above"
    shallow = refinement.refine_representative(lift, score, threshold=2, limits=AssessmentLimits(exclusion_through=1))
    assert shallow["result"]["pauli"]["lower_bound"] == 2 and shallow["predicate"] == "unresolved"


def test_workflow_refusal_and_inspection_budget_cannot_weaken_or_release_unchecked_claims():
    lift, score = bicycle(policy=AssessmentLimits(exclusion_through=1))
    defaults = AssessmentLimits()
    baseline_cost = refinement.refine_representative(lift, score, threshold=1)["reader_usage"]
    costs = baseline_cost["exclusion_verify_steps"]
    for policy, label in (
            (replace(defaults, execution=replace(defaults.execution, max_exclusion_verify_steps=0)),
             "execution_refused"),
            (replace(defaults, inspection=replace(defaults.inspection, max_exclusion_verify_steps=costs)),
             "inspection_refused")):
        r = refinement.refine_representative(lift, score, threshold=2, limits=policy)
        assert r["refinement_status"] == label and r["predicate"] == "unresolved"
        assert r["result"] == r["baseline"] and r["run"] == score["run"]
        assert r["exclusion_steps"] > 0 and r["evidence_origin"] == "baseline"
        assert refinement.inspect_refinement(lift, score, r, limits=policy)["reader_status"] == "checked"
    tiny = replace(defaults, inspection=replace(defaults.inspection, max_exclusion_verify_steps=0))
    refused = refinement.refine_representative(lift, score, threshold=2, limits=tiny)
    assert refused["status"] == "budget_exhausted" and refused["result"] is None


def test_forged_exclusion_with_new_record_id_cannot_gain_coverage(monkeypatch):
    lift, score = bicycle(13, 4, policy=AssessmentLimits(exclusion_through=3))
    native = refinement.certify_low_weight

    def forged(*args, **kwargs):
        proof = native(*args, **kwargs)
        assert proof["status"] == "found"
        proof.update(status="excluded", claim={"predicate": "nontrivial_weight_exclusion", "through": 4},
                     witness=None, memberships=[])
        proof["record_id"] = refinement.low_weight_id(proof)
        return proof

    monkeypatch.setattr(refinement, "certify_low_weight", forged)
    r = refinement.refine_representative(lift, score, threshold=4, limits=AssessmentLimits(exclusion_through=4))
    assert r["refinement_status"] == "execution_refused" and r["evidence_origin"] == "baseline"
    assert r["result"]["pauli"] == dict(lower_bound=4, upper_bound=5)
    assert r["predicate"] == "unresolved"


def test_rehashed_swapped_or_inflated_receipt_rejected():
    lift, score = bicycle()
    improved = refinement.refine_representative(lift, score, threshold=2)
    old = refinement.refine_representative(lift, score, threshold=0)
    other, other_score = bicycle(5, 1)
    foreign = refinement.refine_representative(other, other_score, threshold=1)
    altered = [dict(improved, predicate="at_or_below"), dict(improved, objective=[2, 4, -4, -4]),
               dict(improved, evidence_origin="baseline"), dict(old, evidence_origin="refinement"),
               dict(improved, source=foreign["source"]), dict(improved, run=foreign["run"], program=foreign["program"]),
               dict(foreign, representative=score["representative"], source=score["source"],
                    baseline_score_digest=digest(score))]
    for record in altered:
        review = refinement.inspect_refinement(lift, score, record)
        assert review["reader_status"] == "invalid_record" and review["predicate"] is None
    forged = dict(score, pauli={"lower_bound": 3, "upper_bound": 3, "status": "exact"})
    assert refinement.refine_representative(lift, forged, threshold=2)["status"] == "invalid_record"
