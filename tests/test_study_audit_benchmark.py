from copy import deepcopy
import importlib.util
from pathlib import Path

import pytest

from qeclang.algebra import BinaryMatrix
from qeclang.constructions.records import fingerprint, to_dict
from qeclang.experiments.assessment import AssessmentLimits
from qeclang.experiments.study import _candidate, run_study
from qeclang.experiments.study_trial import StudyTrialNotFound, read_trial


@pytest.fixture
def campaign():
    path = Path(__file__).parents[1] / "scripts/benchmark_study_audit.py"
    spec = importlib.util.spec_from_file_location("study_audit_benchmark", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_finite_oracle_does_not_reuse_native_rank_or_distance_algorithms(campaign, monkeypatch):
    construction = _candidate((0, 1), (0, 1), 3)
    def forbidden(*args, **kwargs):
        raise AssertionError("finite oracle must use explicit spans and physical supports")
    for name in ("rank", "rref", "row_basis", "nullspace", "solve", "contains"):
        monkeypatch.setattr(BinaryMatrix, name, forbidden)
    oracle = campaign.finite_oracle({"construction": to_dict(construction),
                                     "construction_fingerprint": fingerprint(construction)})
    assert (oracle["n"], oracle["k"]) == (6, 2)
    assert [oracle["sectors"][s]["distance"] for s in ("x", "z")] == [2, 2]
    assert all(0 < oracle["sectors"][s]["support_candidates"] <= 63 for s in ("x", "z"))


def test_oracle_rejects_false_fresh_or_joint_checked_intervals(campaign):
    oracle = {"source": "0" * 64, "n": 6, "k": 2, "rank_x": 2, "rank_z": 2,
              "sectors": {s: {"distance": 2} for s in ("x", "z")}}
    interval = {"lower_bound": 2, "upper_bound": 2, "status": "exact"}
    audit = {"assessment": {**{k: v for k, v in oracle.items() if k != "sectors"},
                            "sectors": {s: {"interval": interval.copy()} for s in ("x", "z")},
                            "pauli": interval.copy()},
             "comparison": {"sectors": {s: {"joint_checked": [2, 2]} for s in ("x", "z")}}}
    assert campaign.oracle_check(audit, oracle)["status"] == "compatible"
    wrong = deepcopy(audit)
    wrong["assessment"]["sectors"]["x"]["interval"].update(lower_bound=3, upper_bound=3)
    assert campaign.oracle_check(wrong, oracle)["status"] == "failed"
    wrong = deepcopy(audit)
    wrong["comparison"]["sectors"]["z"]["joint_checked"] = [3, 4]
    assert campaign.oracle_check(wrong, oracle)["status"] == "failed"


def test_witness_revalidation_is_not_counted_as_fresh_assessment_strengthening(campaign):
    audit = {"status": "consistent", "stored": {"distance_x": {"lower_bound": 1, "upper_bound": 2}},
             "assessment": {"n": 6, "k": 2, "sectors": {
                 "x": {"interval": {"lower_bound": 1, "upper_bound": 4, "status": "bounded"}}}},
             "comparison": {"sectors": {"x": {"status": "witness_supported", "joint_checked": [1, 2]}}}}
    result = campaign.cohort_summary([{"audit": audit}])
    assert result["numerically_strengthened_sector_intervals"] == 0
    assert result["sector_comparisons"]["witness_supported"] == 1


def test_copied_control_changes_claim_without_touching_original(campaign, tmp_path):
    original, copied = tmp_path / "source.sqlite", tmp_path / "control.sqlite"
    run_study(original, campaign.configuration(5, 1, "random"), target_trials=1)
    before = campaign.database_state(original)
    mutation = campaign.saved_k_control(original, copied)
    assert campaign.database_state(original) == before
    old_origin, old = read_trial(original, 0, max_bytes=4_000_000)
    new_origin, new = read_trial(copied, 0, max_bytes=4_000_000)
    assert old_origin == new_origin
    assert mutation == {"field": "parameters.k", "before": 0, "after": 1}
    assert old["parameters"]["k"] == 0 and new["parameters"]["k"] == 1


def test_missing_trial_error_is_retained_as_a_typed_refusal(campaign, monkeypatch):
    def missing(*args, **kwargs):
        raise StudyTrialNotFound("missing trial")
    monkeypatch.setattr(campaign, "audit_trial", missing)
    row = campaign.one_audit("unused", 999, AssessmentLimits(), scenario="copy", arm="ordinary",
                             control="missing_trial")
    assert row["audit"] is None and row["error"]["input_refusal"]
    assert row["error"]["type"] == "StudyTrialNotFound"
