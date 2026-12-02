import sqlite3

from qeclang.experiments.study import StudyConfig, run_study
from qeclang.experiments import study_storage as storage


def test_summary_remains_consistent_during_concurrent_commit(tmp_path, monkeypatch):
    path = tmp_path/"study"
    cfg = StudyConfig(lift=3, terms=0)
    run_study(path, cfg, target_trials=0)
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA journal_mode=WAL")
    count = storage.trial_count
    def interleaved(reader):
        result = count(reader)
        monkeypatch.setattr(storage, "trial_count", count)
        run_study(path, cfg, target_trials=1)
        return result
    monkeypatch.setattr(storage, "trial_count", interleaved)
    prior = storage.read_study(path)
    assert (prior.trials, prior.unique_evaluations, prior.cache_hits, prior.pareto) == (0, 0, 0, ())
    assert storage.read_study(path).trials == 1
