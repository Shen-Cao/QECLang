from dataclasses import replace
import json
from pathlib import Path
import shutil
import sqlite3

import pytest

from qeclang.constructions.records import canonical_json, digest
from qeclang.experiments import feedback_audit as audit
from qeclang.experiments.checked_study import CheckedStudyConfig
from qeclang.experiments.feedback_study import FeedbackPolicy, run_feedback_study
from qeclang.experiments.refinement_decision import ContenderLimits


CONFIG = CheckedStudyConfig(13, 2, strategy="mutate", seed=104729)


@pytest.fixture(scope="module")
def original(tmp_path_factory):
    path = tmp_path_factory.mktemp("feedback-audit") / "study.sqlite"
    summary = run_feedback_study(path, CONFIG, target_trials=4)
    assert summary["event_reasons"]["comparison_promoted"] == 1
    return path, summary


def copy_study(original, path):
    return Path(shutil.copyfile(original[0], path))


def rewrite_receipt(db, edit):
    old, = db.execute("SELECT receipt FROM feedback_events WHERE trial=2").fetchone()
    receipt = json.loads(old)
    edit(receipt)
    new = canonical_json(receipt)
    db.execute("UPDATE feedback_events SET receipt=?,receipt_digest=?,receipt_bytes=? WHERE trial=2",
               (new, digest(receipt), len(new)))
    db.execute("UPDATE feedback_totals SET receipt_bytes=receipt_bytes+?", (len(new)-len(old),))


def test_replays_parent_promotion_and_complete_work_without_production(original, monkeypatch):
    from qeclang.algebra import BinaryMatrix
    from qeclang.experiments import score_refinement

    def trap(*args, **kwargs):
        pytest.fail("audit executed a rank or distance producer")

    for name in ("certify_low_weight", "certify_syndrome_branch", "execute"):
        monkeypatch.setattr(score_refinement, name, trap)
    for name in ("solve", "rank", "rref", "row_basis"):
        monkeypatch.setattr(BinaryMatrix, name, trap)
    path, summary = original
    before = path.read_bytes()
    checked = audit.audit_feedback_study(path)
    assert checked["status"] == "checked" and checked["verified_comparisons"] == 1
    assert checked["promotions"] == 1 and checked["winner_trial"] == checked["best_parent"] == 2
    for key in ("event_reasons", "comparisons", "total_exclusion_steps", "receipt_bytes", "assessment_steps",
                "comparison_steps", "total_stored_bytes"):
        assert checked[key] == summary[key]
    assert checked["reader_usage"]["refinement_calls"] == 2 and before == path.read_bytes()


@pytest.mark.parametrize("edit", [
    lambda r: r["subjects"]["incumbent"].update(trial=1),
    lambda r: r["subjects"]["challenger"].update(first_trial=1),
    lambda r: r["subjects"]["challenger"]["proposal"].update(parent_trial=1),
    lambda r: r["subjects"]["challenger"]["score"].update(exclusion_steps=0),
    lambda r: r["usage"].update(selected_bytes=0),
    lambda r: r["attempts"][0].update(threshold=1),
    lambda r: r["attempts"][1].update(allowance=r["attempts"][0]["allowance"]),
    lambda r: r["subjects"]["incumbent"]["final"].update(upper_bound=1),
    lambda r: r["limits"].update(max_exclusion_steps=0),
    lambda r: r["study"]["config"].update(terms=1),
])
def test_rehashed_receipt_cannot_change_subjects_schedule_or_promotion(original, tmp_path, edit):
    path = copy_study(original, tmp_path/"altered.sqlite")
    with sqlite3.connect(path) as db:
        rewrite_receipt(db, edit)
    result = audit.audit_feedback_study(path)
    assert result["status"] == "invalid_record" and result["at_trial"] == 2
    assert result["verified_comparisons"] == 0


@pytest.mark.parametrize("query", [
    "UPDATE feedback_events SET winner_after=0,reason='comparison_retained' WHERE trial=2",
    "UPDATE feedback_events SET incumbent_before=0 WHERE trial=3",
    "UPDATE feedback_events SET allowance=allowance+1 WHERE trial=2",
    "UPDATE feedback_events SET steps=steps+1 WHERE trial=2",
    "DELETE FROM feedback_events WHERE trial=2",
    "UPDATE feedback_totals SET winner_trial=0",
    "UPDATE feedback_totals SET comparisons=comparisons+1",
    "UPDATE checked_totals SET exclusion_steps=exclusion_steps+1",
])
def test_event_and_summary_corruption(original, tmp_path, query):
    path = copy_study(original, tmp_path/"altered.sqlite")
    with sqlite3.connect(path) as db:
        db.execute(query)
    assert audit.audit_feedback_study(path)["status"] == "invalid_record"


@pytest.mark.parametrize("policy, checked_pairs, discarded", [
    (FeedbackPolicy(mode="earliest"), 0, 0),
    (FeedbackPolicy(max_comparisons=0), 0, 0),
    (FeedbackPolicy(max_receipt_bytes=0), 0, 0),
    (FeedbackPolicy(max_receipt_bytes=1), 0, 1),
    (FeedbackPolicy(contender=ContenderLimits(max_input_bytes=0)), 0, 0),
    (FeedbackPolicy(contender=ContenderLimits(max_lift_comparison_units=0)), 0, 0),
    (FeedbackPolicy(contender=ContenderLimits(max_exclusion_steps=0)), 1, 0),
])
def test_refusals_and_exact_budget_without_promoting(tmp_path, policy, checked_pairs, discarded):
    path = tmp_path/"study.sqlite"
    summary = run_feedback_study(path, CONFIG, policy=policy, target_trials=3)
    result = audit.audit_feedback_study(path)
    assert result["status"] == "checked" and result["promotions"] == 0
    assert result["verified_comparisons"] == checked_pairs and result["discarded_comparisons"] == discarded
    assert result["event_reasons"] == summary["event_reasons"]


def test_reader_ceilings_and_snapshot_consistency(original, tmp_path, monkeypatch):
    path = copy_study(original, tmp_path/"snapshot.sqlite")
    limits = audit.FeedbackReplayLimits()
    for key in ("max_trials", "max_evaluations", "max_input_bytes", "max_proposal_sites",
                "max_comparisons", "max_refinement_calls", "max_lift_comparison_units"):
        result = audit.audit_feedback_study(path, limits=replace(limits, **{key: 0}))
        assert result["status"] == "budget_exhausted" and result["winner_trial"] is None
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA journal_mode=WAL")
    replay = audit._event

    def concurrent_change(db, row, *args):
        if row["trial"] == 0:
            with sqlite3.connect(path) as other:
                other.execute("UPDATE feedback_totals SET winner_trial=0")
        return replay(db, row, *args)

    monkeypatch.setattr(audit, "_event", concurrent_change)
    assert audit.audit_feedback_study(path)["status"] == "checked"
    monkeypatch.setattr(audit, "_event", replay)
    assert audit.audit_feedback_study(path)["status"] == "invalid_record"
