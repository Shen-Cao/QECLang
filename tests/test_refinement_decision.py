from dataclasses import replace
import json
import sqlite3

import pytest

from qeclang.constructions.cyclic_affine import AffineLimits
from qeclang.constructions.records import canonical_json
from qeclang.experiments import checked_study_storage as storage
from qeclang.experiments import refinement_decision as decision
from qeclang.experiments.checked_study import CheckedStudyConfig, run_checked_study
from qeclang.experiments.refinement_decision import ContenderLimits, compare_study_contenders


def study(path, *, lift=5, terms=2, trials=6, identity="description", **options):
    cfg = CheckedStudyConfig(lift, terms, seed=104729, identity=identity, **options)
    run_checked_study(path, cfg, target_trials=trials)
    return cfg


def forbidden(*args, **kwargs):
    raise AssertionError("unexpected producer")


def test_known_order_and_exact_tie_use_only_existing_evidence(tmp_path, monkeypatch):
    path = tmp_path/"baseline"
    study(path)
    before = path.read_bytes()
    monkeypatch.setattr(decision, "refine_representative", forbidden)
    for incumbent, challenger, expected in ((0, 4, "incumbent_better"), (4, 0, "challenger_better"),
                                           (0, 1, "equal"), (0, 0, "same_representative")):
        result = compare_study_contenders(path, incumbent, challenger)
        assert (result["status"], result["decision"]) == ("checked", expected)
        assert result["usage"]["calls"] == result["usage"]["exclusion_steps"] == 0
        assert result["usage"]["rank_records_verified"] == (2 if incumbent == challenger else 4)
        assert all(subject["baseline"] == subject["final"] for subject in result["subjects"].values())
    assert path.read_bytes() == before


def test_checked_same_representative_does_not_assert_an_exact_distance(tmp_path):
    path = tmp_path/"orbit"
    study(path, lift=13, identity="affine", trials=2)
    result = compare_study_contenders(path, 0, 1)
    old, new = result["subjects"].values()
    assert old["raw_fingerprint"] != new["raw_fingerprint"]
    assert result["decision"] == "same_representative" and old["baseline"]["status"] == "bounded"
    assert result["usage"]["rank_records_verified"] == 2 and result["usage"]["calls"] == 0


@pytest.mark.parametrize("option", ["zero_evaluations", "zero_recon", "no_logicals", "storage"])
def test_unscored_contenders_have_no_finite_order(tmp_path, option):
    path = tmp_path/option
    kwargs = {"zero_evaluations": dict(max_evaluations=0), "zero_recon": dict(affine=AffineLimits(max_steps=0)),
              "no_logicals": dict(terms=1), "storage": dict(max_score_bytes=0)}[option]
    study(path, identity="affine", trials=2, **kwargs)
    result = compare_study_contenders(path, 0, 1)
    assert (result["status"], result["decision"]) == ("ineligible", "unresolved")
    assert all(row["baseline"] is None for row in result["subjects"].values())
    assert not result["attempts"]


def test_snapshot_rows_share_input_and_reader_budgets(tmp_path):
    path = tmp_path/"caps"
    study(path, trials=2)
    base = compare_study_contenders(path, 0, 1)
    policy = ContenderLimits()
    used = base["usage"]
    for cap, maximum in (("max_input_bytes", used["selected_bytes"]), ("max_proposal_sites", used["proposal_sites"]),
                         ("max_lift_comparison_units", used["lift_comparison_units"])):
        assert compare_study_contenders(path, 0, 1, limits=replace(policy, **{cap: maximum}))["status"] == "checked"
        refusal = compare_study_contenders(path, 0, 1, limits=replace(policy, **{cap: maximum-1}))
        assert refusal["status"] == "budget_exhausted" and refusal["decision"] == "unresolved"
    inspection = replace(policy.assessment.inspection, max_exclusion_verify_steps=used["exclusion_verify_steps"]-1)
    refusal = compare_study_contenders(path, 0, 1, limits=replace(policy, assessment=replace(policy.assessment,
                                                                                          inspection=inspection)))
    assert refusal["status"] == "budget_exhausted"
    assert refusal["subjects"]["incumbent"]["baseline"] is not None
    assert compare_study_contenders(path, 1, True)["status"] == "invalid_record"


def test_overlaps_do_not_establish_strict_order_and_refinements_are_targeted():
    def bounds(low, high):
        return dict(lower_bound=low, upper_bound=high)
    incumbent, challenger = bounds(4,5), bounds(4,6)
    assert decision.interval_decision(incumbent, challenger) == "unresolved"
    assert decision.contender_threshold("challenger", incumbent, challenger) == 4
    assert decision.contender_threshold("incumbent", incumbent, bounds(5,6)) == 4
    assert decision.contender_threshold("challenger", bounds(4,4), bounds(2,4)) == 3
    assert decision.interval_decision(incumbent, bounds(5,6)) == "unresolved"
    assert decision.interval_decision(incumbent, bounds(6,6)) == "challenger_better"
    assert decision.interval_decision(bounds(5,5), bounds(5,6)) == "unresolved"


def test_input_corruption_and_wal_snapshot(tmp_path, monkeypatch):
    path = tmp_path/"moving"
    study(path, trials=2)
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA journal_mode=WAL")
    native = storage.stored_trial
    def interleaved(db, trial, **kwargs):
        row = native(db, trial, **kwargs)
        if trial == 0:
            with sqlite3.connect(path) as writer:
                raw = json.loads(writer.execute("SELECT payload FROM checked_trials WHERE trial=1").fetchone()[0])
                raw["proposal"]["a_support"] = [0,0]
                writer.execute("UPDATE checked_trials SET payload=? WHERE trial=1", (canonical_json(raw),))
        return row
    monkeypatch.setattr(storage, "stored_trial", interleaved)
    assert compare_study_contenders(path, 0, 1)["status"] == "checked"
    assert compare_study_contenders(path, 0, 1)["status"] == "invalid_record"


def test_no_calls_or_work_preserve_overlap(tmp_path, monkeypatch):
    path = tmp_path/"ambiguous"
    study(path, lift=13, identity="affine", trials=3, strategy="mutate", restart_interval=5)
    monkeypatch.setattr(decision, "refine_representative", forbidden)
    for policy in (ContenderLimits(max_exclusion_steps=0), ContenderLimits(max_calls=0),
                   ContenderLimits(assessment=replace(ContenderLimits().assessment, exclusion_through=2))):
        report = compare_study_contenders(path, 0, 2, limits=policy)
        assert report["status"] == "checked" and report["decision"] == "unresolved"
        assert report["usage"]["calls"] == 0 and not report["attempts"]
        assert all(row["baseline"] == row["final"] for row in report["subjects"].values())


@pytest.mark.parametrize("method", ["syndrome_classes", "syndrome_branch"])
def test_checked_challenger_advantage_requires_two_thresholds(tmp_path, method):
    path = tmp_path/"ambiguous"
    study(path, lift=13, identity="affine", trials=3, strategy="mutate", restart_interval=5)
    before = path.read_bytes()
    policy = ContenderLimits(assessment=replace(ContenderLimits().assessment, exclusion_method=method,
                                               exclusion_through=4))
    one = compare_study_contenders(path, 0, 2, limits=replace(policy, max_calls=1))
    assert one["status"] == "checked" and one["decision"] == "unresolved"
    assert one["subjects"]["challenger"]["final"]["lower_bound"] == one["subjects"]["incumbent"]["final"]["upper_bound"]
    report = compare_study_contenders(path, 0, 2, limits=policy)
    assert report["status"] == "checked" and report["decision"] == "challenger_better"
    assert [(a["arm"], a["threshold"]) for a in report["attempts"]] == [("challenger", 4), ("incumbent", 4)]
    assert report["subjects"]["incumbent"]["final"]["upper_bound"] == 4
    assert report["subjects"]["challenger"]["final"]["lower_bound"] == 5
    assert all(row["evidence_origin"] == "refinement" for row in report["subjects"].values())
    assert report["usage"]["exclusion_steps"] == sum(a["refinement"]["exclusion_steps"] for a in report["attempts"])
    assert report["attempts"][1]["allowance"] == policy.max_exclusion_steps - report["attempts"][0]["refinement"]["exclusion_steps"]
    limited = compare_study_contenders(path, 0, 2, limits=replace(policy, max_exclusion_steps=100))
    assert (limited["status"], limited["decision"]) == ("checked", "unresolved")
    assert 0 < limited["usage"]["exclusion_steps"] <= 100
    assert path.read_bytes() == before
