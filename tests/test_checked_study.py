from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
import sqlite3

import pytest

from qeclang.constructions.cyclic_affine import AffineLimits
from qeclang.experiments import checked_study as search
from qeclang.experiments import checked_study_storage as store
from qeclang.experiments.assessment import AssessmentLimits
from qeclang.experiments.study import StudyConfig, run_study
from qeclang.workflow.json_input import JSONLimitExceeded

Config = search.CheckedStudyConfig


@pytest.fixture(autouse=True)
def stable_provenance(monkeypatch):
    monkeypatch.setattr(search, "runtime_provenance", lambda: {"source_sha256": "test_source"})


def rows(path):
    with store.snapshot(path) as db:
        return [db.execute("SELECT * FROM " + table + " ORDER BY 1").fetchall()
                for table in ("checked_metadata", "checked_totals", "checked_evaluations", "checked_trials")]


def test_checked_resume_uses_representative_parents_and_cached_bindings(tmp_path):
    fresh, resumed = tmp_path / "fresh", tmp_path / "resumed"
    cfg = Config(5, 2, strategy="mutate", restart_interval=4)
    search.run_checked_study(resumed, cfg, target_trials=2)
    result = search.run_checked_study(resumed, cfg, target_trials=8)
    assert result == search.run_checked_study(fresh, cfg, target_trials=8)
    assert rows(fresh) == rows(resumed)
    assert search.config_from_dict(asdict(cfg)) == cfg
    assert result["evaluations"] == 2 and result["representative_cache_hits"] == 6
    assert result["pareto_count"] == 1 and result["pareto"][0]["objective"] == [2, 3, -4, -4]
    decisions = [search.read_checked_trial(fresh, i) for i in range(8)]
    assert decisions[0]["proposal"]["parent_trial"] is None
    assert decisions[1]["proposal"]["parent_trial"] == 0 and decisions[2]["proposal"]["parent_trial"] == 1
    assert decisions[4]["proposal"]["parent_trial"] is None
    assert decisions[0]["raw_fingerprint"] != decisions[0]["representative_fingerprint"]
    assert decisions[1]["raw_fingerprint"] != decisions[1]["representative_fingerprint"]
    assert sum(row["evaluation_steps"] for row in decisions if row["trial_status"] == "evaluated") == result["exclusion_steps"]
    assert all(row["score"]["representative"] == row["representative_fingerprint"] for row in decisions)
    assert search.read_checked_study(fresh, max_frontier=0)["pareto"] == []
    assert search.read_checked_study(fresh)["trials"] == 8


def test_checked_study_refusals_and_repeated_raw_proposals(tmp_path):
    cfg = Config(3, 0, max_evaluations=0)
    path = tmp_path/"capped"
    summary = search.run_checked_study(path, cfg, target_trials=4)
    assert summary["trial_statuses"] == {"evaluation_limit": 4} and summary["exact_repeats"] == 3
    row = search.read_checked_trial(path, 1)
    assert row["score"] is row["first_trial"] is None and row["representative"] is not None
    summary = search.run_checked_study(tmp_path/"unresolved", replace(cfg, affine=AffineLimits(max_steps=0)),
                                      target_trials=4)
    row = search.read_checked_trial(tmp_path/"unresolved", 2)
    assert row["trial_status"] == "identity_refused"
    assert row["identity"]["action"] is row["identity"]["canonical_key"] is row["representative"] is None
    assert summary["evaluations"] == 0 and summary["exclusion_steps"] == 0
    assert summary["exact_repeats"] == 3 and summary["orbit_hits"] == 0


def test_cached_ineligible_representative_and_evaluation_cap(tmp_path):
    path = tmp_path/"one"
    cfg = Config(5, 2, max_evaluations=1)
    result = search.run_checked_study(path, cfg, target_trials=30)
    assert result["evaluations"] == 1 and result["trial_statuses"]["evaluation_limit"] > 0
    assert result["orbit_hits"] > 0
    for terms in (1, 5):
        cfg = Config(5, terms, strategy="mutate", max_evaluations=1)
        result = search.run_checked_study(tmp_path/str(terms), cfg, target_trials=3)
        assert result["evaluations"] == 1 and result["representative_cache_hits"] == 2
        if terms == 1:
            assert result["pareto"] == []
            assert result["evaluation_statuses"] == {"no_logicals": 1}
            assert search.read_checked_trial(tmp_path/str(terms), 1)["proposal"]["kind"] == "restart"


def test_inspection_refusal_and_global_producer_budget(tmp_path):
    path = tmp_path/"spent"
    cfg = Config(5, 2, identity="description", max_total_exclusion_steps=15)
    result = search.run_checked_study(path, cfg, target_trials=4)
    rem = cfg.max_total_exclusion_steps
    for i in range(4):
        row = search.read_checked_trial(path, i)
        if row["trial_status"] == "evaluated":
            assert row["effective_exclusion_steps"] == min(rem, cfg.assessment.max_exclusion_steps)
            rem -= row["evaluation_steps"]
    assert 0 <= 15-rem == result["exclusion_steps"] <= 15
    incomplete = Config(3, 2, strategy="mutate", assessment=AssessmentLimits(max_basis_bits=0))
    result = search.run_checked_study(tmp_path/"incomplete", incomplete, target_trials=3)
    assert not result["pareto"]
    assert result["evaluation_statuses"] == {"incomplete": 1}
    assert search.read_checked_trial(tmp_path/"incomplete", 2)["proposal"]["parent_trial"] is None


def test_retained_bytes_and_oversized_proof_refusals(tmp_path):
    cfg = Config(3, 2, max_score_bytes=0)
    path = tmp_path/"small"
    result = search.run_checked_study(path, cfg, target_trials=3)
    assert result["evaluation_statuses"] == {"storage_limit": 1}
    assert result["pareto"] == [] and result["exclusion_steps"] > 0
    assert result["representative_cache_hits"] == 2
    with store.snapshot(path) as db:
        size = db.execute("SELECT sum(length(payload)) FROM checked_trials").fetchone()[0]
        size += db.execute("SELECT sum(length(manifest)+length(score)) FROM checked_evaluations").fetchone()[0]
        assert size == result["stored_bytes"]
    capped = search.run_checked_study(tmp_path/"cap", replace(cfg, max_storage_bytes=size-1), target_trials=3)
    assert capped["trials"] == 2 and capped["stop_reason"] == "storage_limit"
    assert result["evaluations"] == capped["evaluations"] == 1
    with pytest.raises(JSONLimitExceeded):
        search.read_checked_trial(path, 0, max_bytes=10)
    row = search.read_checked_trial(path, 0)
    assert search.read_checked_trial(path, 0, max_bytes=row["selected_bytes"]) == row
    with pytest.raises(JSONLimitExceeded):
        search.read_checked_trial(path, 0, max_bytes=row["selected_bytes"]-1)


def test_incompatible_databases_and_atomic_rollback(tmp_path, monkeypatch):
    legacy, path = tmp_path/"old", tmp_path/"new"
    run_study(legacy, StudyConfig(lift=3), target_trials=1)
    before = legacy.read_bytes()
    cfg = Config(3, 2)
    with pytest.raises(ValueError, match="schema"):
        search.run_checked_study(legacy, cfg, target_trials=1)
    assert before == legacy.read_bytes()
    original = store.insert_trial
    def interrupt(*args):
        raise RuntimeError("after score")
    monkeypatch.setattr(store, "insert_trial", interrupt)
    with pytest.raises(RuntimeError, match="after score"):
        search.run_checked_study(path, cfg, target_trials=1)
    snapshot = search.read_checked_study(path)
    assert snapshot["trials"] == snapshot["evaluations"] == snapshot["exclusion_steps"] == 0
    monkeypatch.setattr(store, "insert_trial", original)
    search.run_checked_study(path, cfg, target_trials=2)
    before = rows(path)
    with pytest.raises(ValueError, match="schema"):
        run_study(path, StudyConfig(lift=3), target_trials=0)
    with pytest.raises(ValueError, match="mismatch"):
        search.run_checked_study(path, replace(cfg, max_total_exclusion_steps=0), target_trials=2)
    assert before == rows(path)
    with sqlite3.connect(path) as db:
        db.execute("UPDATE checked_evaluations SET lower_bound=99 WHERE first_trial=0")
    with pytest.raises(ValueError, match="binding"):
        search.read_checked_trial(path, 0)


def test_two_checked_writers_match_one_uninterrupted_run(tmp_path):
    cfg = Config(5, 2, strategy="mutate")
    path = tmp_path/"concurrent"
    with ThreadPoolExecutor(2) as pool:
        left = pool.submit(search.run_checked_study, path, cfg, target_trials=6)
        right = pool.submit(search.run_checked_study, path, cfg, target_trials=10)
        assert left.result()["trials"] >= 6
        assert right.result()["trials"] == 10
    search.run_checked_study(tmp_path/"fresh", cfg, target_trials=10)
    assert rows(path) == rows(tmp_path/"fresh")
