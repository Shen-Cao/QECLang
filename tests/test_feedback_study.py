from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
import sqlite3

import pytest

from qeclang.experiments import checked_study_storage as base
from qeclang.experiments import feedback_storage as storage
from qeclang.experiments import feedback_study as search
from qeclang.experiments.checked_study import CheckedStudyConfig, read_checked_study, run_checked_study
from qeclang.experiments.refinement_decision import ContenderLimits
from qeclang.workflow.json_input import JSONLimitExceeded


@pytest.fixture
def config():
    return CheckedStudyConfig(13, 2, seed=104729, strategy="mutate", identity="affine",
                              restart_interval=5, max_evaluations=6, max_total_exclusion_steps=60_000)


def rows(path):
    with storage.snapshot(path) as db:
        return [db.execute("SELECT * FROM "+name+" ORDER BY 1").fetchall()
                for name in storage.SQL if not name.startswith("checked_parent") and not name.startswith("checked_raw")]


def test_refined_parent_changes_the_next_actual_mutation(tmp_path, config):
    def run(mode):
        path = tmp_path/mode
        policy = search.FeedbackPolicy(mode=mode)
        result = search.run_feedback_study(path, config, policy=policy, target_trials=6)
        return result, [search.read_feedback_event(path, i) for i in range(6)]
    active, events = run("refine_ties")
    control, previous = run("earliest")
    assert all(events[i]["trial"]["proposal"] == previous[i]["trial"]["proposal"] for i in range(3))
    event = events[2]["event"]
    assert event["comparison_status"] == "checked" and event["reason"] == "comparison_promoted"
    assert (event["decision"], event["incumbent_before"], event["winner_after"]) == ("challenger_better", 0, 2)
    assert event["receipt"]["study"] == events[2]["study"]
    assert events[3]["trial"]["proposal"]["parent_trial"] == 2
    assert previous[3]["trial"]["proposal"]["parent_trial"] == 0
    assert events[3]["trial"]["proposal"]["a_support"] != previous[3]["trial"]["proposal"]["a_support"] or (
        events[3]["trial"]["proposal"]["b_support"] != previous[3]["trial"]["proposal"]["b_support"])
    assert events[5]["trial"]["proposal"]["parent_trial"] is None
    assert active["comparison_steps"] == event["steps"] == event["receipt"]["usage"]["exclusion_steps"]
    assert active["receipt_bytes"] == event["receipt_bytes"]
    assert control["comparison_steps"] == control["comparisons"] == 0
    assert active["assessment_steps"]+active["comparison_steps"] == active["total_exclusion_steps"]


def test_resumption_and_storage_share_all_previous_costs(tmp_path, config):
    cfg = replace(config, max_total_exclusion_steps=6_500)
    path = tmp_path/"resume"
    search.run_feedback_study(path, cfg, target_trials=2)
    search.run_feedback_study(path, cfg, target_trials=3)
    summary = search.run_feedback_study(path, cfg, target_trials=8)
    fresh = tmp_path/"fresh"
    assert search.run_feedback_study(fresh, cfg, target_trials=8) == summary
    assert rows(path) == rows(fresh)
    remaining = cfg.max_total_exclusion_steps
    for i in range(8):
        item = search.read_feedback_event(path, i)
        trial, event = item["trial"], item["event"]
        if trial["trial_status"] == "evaluated":
            assert trial["effective_exclusion_steps"] == min(remaining, cfg.assessment.max_exclusion_steps)
            remaining -= trial["evaluation_steps"]
        if event["comparison_status"] is not None:
            assert event["allowance"] == min(remaining, search.FeedbackPolicy().contender.max_exclusion_steps)
            remaining -= event["steps"]
        assert remaining >= 0
    assert summary["total_exclusion_steps"] == cfg.max_total_exclusion_steps-remaining
    assert summary["total_stored_bytes"] == summary["stored_bytes"] + summary["receipt_bytes"]


@pytest.mark.parametrize("policy,reason,cost", [
    (search.FeedbackPolicy(max_comparisons=0), "comparison_limit", False),
    (search.FeedbackPolicy(max_receipt_bytes=0), "receipt_limit", False),
    (search.FeedbackPolicy(max_total_receipt_bytes=0), "receipt_limit", False),
    (search.FeedbackPolicy(max_receipt_bytes=1), "receipt_discarded", True),
    (search.FeedbackPolicy(contender=ContenderLimits(max_exclusion_steps=0)), "comparison_retained", False),
    (search.FeedbackPolicy(contender=ContenderLimits(max_input_bytes=0)), "comparison_retained", False),
])
def test_refused_unretained_and_zero_cost_ties_never_promote(tmp_path, config, policy, reason, cost):
    path = tmp_path/"study"
    summary = search.run_feedback_study(path, config, policy=policy, target_trials=4)
    event = search.read_feedback_event(path, 2)["event"]
    assert event["reason"] == reason and event["winner_after"] == 0
    assert (event["steps"] > 0) == cost
    assert summary["comparison_steps"] == event["steps"]
    started = reason in ("comparison_retained", "receipt_discarded")
    assert summary["comparisons"] == int(started)
    assert (event["allowance"] is not None) == started
    assert (event["receipt"] is not None) == (reason == "comparison_retained")
    if policy.contender.max_input_bytes == 0:
        assert event["comparison_status"] == "budget_exhausted"
    assert search.read_feedback_event(path, 3)["trial"]["proposal"]["parent_trial"] == 0
    assert search.policy_from_dict(asdict(policy)) == policy


def test_event_and_trial_rollback_both_producer_stages(tmp_path, config, monkeypatch):
    path = tmp_path/"interrupted"
    search.run_feedback_study(path, config, target_trials=2)
    prior = rows(path)
    original = storage.insert_event
    def interrupt(db, event, receipt):
        original(db, event, receipt)
        raise RuntimeError("after inserting decision")
    with monkeypatch.context() as patch:
        patch.setattr(storage, "insert_event", interrupt)
        with pytest.raises(RuntimeError, match="after inserting decision"):
            search.run_feedback_study(path, config, target_trials=3)
    assert rows(path) == prior
    with monkeypatch.context() as patch:
        patch.setattr(search, "compare_snapshot", lambda *args, **kwargs: {"status":"invalid_record", "reason":"mismatch"})
        with pytest.raises(ArithmeticError, match="eligible representatives"):
            search.run_feedback_study(path, config, target_trials=3)
    assert rows(path) == prior
    assert search.run_feedback_study(path, config, target_trials=3)["winner_trial"] == 2


def test_format_isolation_policy_lock_and_joint_event_reads(tmp_path, config):
    checked, feedback = tmp_path/"checked", tmp_path/"feedback"
    run_checked_study(checked, config, target_trials=0)
    before = checked.read_bytes()
    with pytest.raises(ValueError, match="schema"):
        search.run_feedback_study(checked, config, target_trials=1)
    assert before == checked.read_bytes()
    search.run_feedback_study(feedback, config, target_trials=3)
    before = feedback.read_bytes()
    with pytest.raises(ValueError, match="schema"):
        read_checked_study(feedback)
    with pytest.raises(ValueError, match="schema"):
        run_checked_study(feedback, config, target_trials=4)
    with pytest.raises(ValueError, match="mismatch"):
        search.run_feedback_study(feedback, config, target_trials=3, policy=search.FeedbackPolicy(mode="earliest"))
    assert before == feedback.read_bytes()
    row = search.read_feedback_event(feedback, 2)
    assert search.read_feedback_event(feedback, 2, max_bytes=row["selected_bytes"]) == row
    with pytest.raises(JSONLimitExceeded):
        search.read_feedback_event(feedback, 2, max_bytes=row["selected_bytes"]-1)
    with sqlite3.connect(feedback) as db:
        db.execute("UPDATE feedback_events SET receipt_digest=? WHERE trial=2", ("0"*64,))
    with pytest.raises(ValueError, match="digest"):
        search.read_feedback_event(feedback, 2)


def test_concurrent_feedback_writers_serialize_parent_histories(tmp_path, config):
    path = tmp_path/"together"
    with ThreadPoolExecutor(2) as pool:
        left = pool.submit(search.run_feedback_study, path, config, target_trials=4)
        right = pool.submit(search.run_feedback_study, path, config, target_trials=6)
        assert left.result()["trials"] >= 4 and right.result()["trials"] == 6
    fresh = tmp_path/"fresh"
    search.run_feedback_study(fresh, config, target_trials=6)
    assert rows(path) == rows(fresh)


def test_empty_or_unscored_history_is_finite_and_preserved(tmp_path, config):
    path = tmp_path/"none"
    cfg = replace(config, terms=1, max_evaluations=1)
    result = search.run_feedback_study(path, cfg, target_trials=5)
    assert result["comparisons"] == 0 and result["winner_trial"] is None
    assert result["event_reasons"] == {"unscored": 1, "cached": 4}
    with storage.snapshot(path) as db:
        assert base.totals(db)[0] == 5
    with pytest.raises(ValueError, match="mutate"):
        search.run_feedback_study(path, replace(cfg, strategy="random"), target_trials=1)
