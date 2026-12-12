"""Test study protocol separation, resumption, cache linkage and reader quotas."""
from dataclasses import replace
import json
import sqlite3

import pytest

from qeclang.constructions import LiftedProduct
from qeclang.constructions.cyclic_affine import AffineLimits
from qeclang.constructions.records import canonical_json, digest
from qeclang.experiments.checked_study import CheckedStudyConfig, read_checked_study, run_checked_study
from qeclang.experiments.checked_study_audit import audit_checked_study
from qeclang.experiments.cyclic_portfolio import CyclicPortfolioLimits, PhysicalLimits
from qeclang.experiments.portfolio_study import (
    PortfolioReplayLimits, PortfolioStudyConfig, audit_portfolio_study,
    read_portfolio_study, read_portfolio_trial, run_portfolio_study,
)
from qeclang.experiments.portfolio_study import score
from qeclang.workflow.json_input import JSONLimitExceeded


BASE = PortfolioStudyConfig(11, 2, seed=17, strategy="mutate", restart_interval=4,
                            max_trials=24, portfolio=CyclicPortfolioLimits(physical=PhysicalLimits(max_axis=0)))


def _forbid(*args, **kwargs):
    pytest.fail("unexpected binary expansion or search")


def test_symbolic_no_lowering_resume_and_read_only_audit(tmp_path, monkeypatch):
    monkeypatch.setattr(LiftedProduct, "lower", _forbid)
    path, control = tmp_path / "resume.sqlite", tmp_path / "one.sqlite"
    run_portfolio_study(path, BASE, target_trials=7)
    resumed = run_portfolio_study(path, BASE, target_trials=20)
    assert resumed == run_portfolio_study(control, BASE, target_trials=20)
    assert resumed["representative_cache_hits"] and resumed["orbit_hits"]
    assert resumed["production_steps"] > 0 and "exclusion_steps" not in resumed
    assert read_portfolio_study(path) == {**resumed, "stop_reason": "snapshot"}
    rows = [read_portfolio_trial(path, i) for i in range(20)]
    assert rows == [read_portfolio_trial(control, i) for i in range(20)]
    assert sum(r["evaluation_steps"] for r in rows if r["trial_status"] == "evaluated") == resumed["production_steps"]
    for r in rows:
        assert r["score"]["objective"][2:] == [-4, -4]
        if r["trial_status"] == "cached":
            assert rows[r["first_trial"]]["score"] == r["score"]
    monkeypatch.setattr(score, "certify_cyclic_portfolio", _forbid)
    before = path.read_bytes()
    audit = audit_portfolio_study(path)
    assert audit["status"] == "checked" and before == path.read_bytes()
    assert audit["verified_trials"] == 20 and audit["verified_evaluations"] == resumed["evaluations"]
    assert audit["reader_usage"]["historical_production_steps"] == resumed["production_steps"]
    assert audit["reader_usage"]["workflow"]["lift_comparison_units"] > 0
    assert audit["best_parent"] == max(range(20), key=lambda i: rows[i]["score"]["pauli"]["lower_bound"])


@pytest.mark.parametrize("options", [
    {"max_score_bytes": 0}, {"max_evaluations": 0}, {"max_total_steps": 0},
    {"affine": AffineLimits(max_steps=0)}, {"terms": 1},
])
def test_no_parent_from_unscored_or_zero_logical_trial(tmp_path, options):
    path = tmp_path / "no-parent.db"
    config = replace(BASE, **options)
    summary = run_portfolio_study(path, config, target_trials=5)
    assert summary["trials"] == 5 and summary["pareto_count"] == 0
    if "max_score_bytes" in options:
        assert summary["production_steps"] > 0
        assert summary["evaluation_statuses"]["storage_limit"] == summary["evaluations"]
    review = audit_portfolio_study(path)
    assert review["status"] == "checked" and review["best_parent"] is None
    assert review["reader_usage"]["historical_production_steps"] == summary["production_steps"]


def test_one_study_ceiling_over_multiple_fresh_representatives(tmp_path):
    path = tmp_path / "budget.sqlite"
    config = replace(BASE, max_total_steps=20, identity="description")
    summary = run_portfolio_study(path, config, target_trials=7)
    remaining = 20
    for i in range(7):
        row = read_portfolio_trial(path, i)
        if row["trial_status"] == "evaluated":
            assert row["effective_production_steps"] == remaining
            assert row["score"]["receipt"]["limits"]["max_steps"] == remaining
            remaining -= row["evaluation_steps"]
    assert remaining == 0 and summary["production_steps"] == 20
    assert audit_portfolio_study(path)["status"] == "checked"


def test_legacy_and_portfolio_schemas_reject_cross_reads_and_resume(tmp_path):
    first, second = tmp_path / "old.db", tmp_path / "new.db"
    old = CheckedStudyConfig(11, 2)
    run_checked_study(first, old, target_trials=1)
    run_portfolio_study(second, BASE, target_trials=1)
    before = first.read_bytes(), second.read_bytes()
    for wrong, path, other, config in ((read_portfolio_study, first, run_portfolio_study, BASE),
                                        (read_checked_study, second, run_checked_study, old)):
        with pytest.raises(ValueError):
            wrong(path)
        with pytest.raises(ValueError):
            other(path, config, target_trials=2)
    assert audit_portfolio_study(first)["status"] == "invalid_record"
    assert audit_checked_study(second)["status"] == "invalid_record"
    with pytest.raises(ValueError):
        run_portfolio_study(second, replace(BASE, max_total_steps=8), target_trials=2)
    assert before == (first.read_bytes(), second.read_bytes())


def test_cumulative_reader_work_and_byte_admission(tmp_path):
    path = tmp_path / "quota.db"
    config = replace(BASE, terms=4, identity="description")
    run_portfolio_study(path, config, target_trials=4)
    full = audit_portfolio_study(path)
    assert full["status"] == "checked" and full["verified_evaluations"] > 1
    policy, usage = PortfolioReplayLimits(), full["reader_usage"]
    for key in ("cyclic_algebra_steps", "certificates", "exclusion_verify_steps"):
        cap = usage["workflow"][key]
        assert cap > 0
        limit = replace(policy, inspection=replace(policy.inspection, **{"max_" + key: cap-1}))
        result = audit_portfolio_study(path, limits=limit)
        assert result["status"] == "budget_exhausted" and result["best_parent"] is None
        assert result["reader_usage"]["workflow"].get(key, 0) <= cap - 1
    for key in ("selected_bytes", "proposal_sites"):
        field = "max_input_bytes" if key == "selected_bytes" else "max_proposal_sites"
        result = audit_portfolio_study(path, limits=replace(policy, **{field: usage[key]-1}))
        assert result["status"] == "budget_exhausted" and result["best_parent"] is None
    with pytest.raises(JSONLimitExceeded):
        read_portfolio_trial(path, 0, max_bytes=32)


def test_tampering_and_rollback(tmp_path, monkeypatch):
    path = tmp_path / "rollback.db"
    run_portfolio_study(path, BASE, target_trials=1)
    with monkeypatch.context() as patch:
        def crash(*args, **kwargs):
            raise RuntimeError("interrupted after assessment")

        patch.setattr("qeclang.experiments.checked_study_storage.insert_trial", crash)
        with pytest.raises(RuntimeError):
            run_portfolio_study(path, BASE, target_trials=2)
    assert read_portfolio_study(path)["trials"] == 1 and audit_portfolio_study(path)["status"] == "checked"
    run_portfolio_study(path, BASE, target_trials=3)
    with sqlite3.connect(path) as db:
        text, = db.execute("SELECT score FROM checked_evaluations WHERE first_trial=0").fetchone()
        altered = json.loads(text)
        altered["objective"][1] += 1
        db.execute("UPDATE checked_evaluations SET score=?,score_digest=?,lower_bound=lower_bound+1 WHERE first_trial=0",
                   (canonical_json(altered), digest(altered)))
    audit = audit_portfolio_study(path)
    assert audit["status"] == "invalid_record" and audit["at_trial"] == 0 and audit["best_parent"] is None
