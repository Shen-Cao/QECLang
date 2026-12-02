from dataclasses import replace
from hashlib import sha256
import json
import sqlite3

import pytest

from qeclang.cli import main
from qeclang.constructions.cyclic_affine import AffineLimits
from qeclang.constructions.records import canonical_json, digest
from qeclang.experiments.checked_study import CheckedStudyConfig, run_checked_study
from qeclang.experiments.checked_study_audit import StudyReplayLimits, audit_checked_study


def study(path, **options):
    config = replace(CheckedStudyConfig(5, 2, strategy='mutate', seed=17, restart_interval=3), **options)
    return run_checked_study(path, config, target_trials=8)


@pytest.mark.parametrize('options', [{}, {'identity': 'description'}, {'max_evaluations': 0},
                                     {'max_score_bytes': 0}, {'affine': AffineLimits(max_steps=0)},
                                     {'terms': 1}, {'max_total_exclusion_steps': 0}])
def test_read_only_trajectory_including_refusals(tmp_path, options):
    path = tmp_path / 'study.db'
    summary = study(path, **options)
    before = sha256(path.read_bytes()).digest()
    checked = audit_checked_study(path)
    assert checked['status'] == 'checked', checked
    assert checked['verified_trials'] == 8
    assert checked['verified_evaluations'] == summary['evaluations']
    assert checked['reader_usage']['historical_exclusion_steps'] == summary['exclusion_steps']
    assert sha256(path.read_bytes()).digest() == before


def test_reader_limits_stop_replay_without_exposing_a_best_parent(tmp_path):
    path = tmp_path / 'study.db'
    study(path)
    defaults = StudyReplayLimits()
    for limits in (replace(defaults, max_evaluations=0), replace(defaults, max_trials=2),
                   replace(defaults, max_input_bytes=1), replace(defaults, max_proposal_sites=0),
                   replace(defaults, affine=AffineLimits(max_steps=0)),
                   replace(defaults, max_lift_comparison_units=0)):
        result = audit_checked_study(path, limits=limits)
        assert result['status'] == 'budget_exhausted' and result['best_parent'] is None


def test_tampered_parent_and_rehashed_objective_are_detected(tmp_path):
    path = tmp_path / 'study.db'
    study(path)
    with sqlite3.connect(path) as db:
        old, = db.execute('SELECT payload FROM checked_trials WHERE trial=1').fetchone()
        payload = json.loads(old)
        payload['proposal']['parent_trial'] = 99
        db.execute('UPDATE checked_trials SET payload=? WHERE trial=1', (canonical_json(payload),))
    verify = audit_checked_study(path)
    assert verify['status'] == 'invalid_record' and verify['at_trial'] == 1
    with sqlite3.connect(path) as db:
        db.execute('UPDATE checked_trials SET payload=? WHERE trial=1', (old,))
        text, = db.execute('SELECT score FROM checked_evaluations WHERE first_trial=0').fetchone()
        score = json.loads(text)
        score['objective'][1] = 4
        db.execute('UPDATE checked_evaluations SET score=?,score_digest=?,lower_bound=4 WHERE first_trial=0',
                   (canonical_json(score), digest(score)))
    verify = audit_checked_study(path)
    assert verify['status'] == 'invalid_record' and verify['verified_trials'] == 0


def test_audit_reconciles_totals_and_leaves_missing_database_absent(tmp_path):
    path = tmp_path / 'study.db'
    study(path)
    with sqlite3.connect(path) as db:
        db.execute('UPDATE checked_totals SET exclusion_steps=exclusion_steps+1')
    result = audit_checked_study(path)
    assert result['status'] == 'invalid_record' and 'aggregate' in result['reason']
    assert not (tmp_path / 'absent.db').exists()
    assert audit_checked_study(tmp_path / 'absent.db')['status'] == 'invalid_record'
    assert not (tmp_path / 'absent.db').exists()


@pytest.mark.parametrize('sql', [
    "UPDATE checked_trials SET payload=payload || ' ' WHERE trial=0",
    "UPDATE checked_evaluations SET score=score || ' ' WHERE first_trial=0",
])
def test_stored_byte_totals_require_canonical_payloads(tmp_path, sql):
    path = tmp_path / 'study.db'
    study(path)
    with sqlite3.connect(path) as db:
        db.execute(sql)
    assert audit_checked_study(path)['status'] == 'invalid_record'


@pytest.mark.parametrize('field', ['max_lift_comparison_units', 'max_rank_bits', 'max_basis_bits'])
def test_rehashed_zero_historical_budget_cannot_explain_a_scored_evaluation(tmp_path, field):
    path = tmp_path / 'study.db'
    study(path)
    with sqlite3.connect(path) as db:
        payload = json.loads(db.execute('SELECT payload FROM checked_metadata').fetchone()[0])
        policy = payload['config'] if field == 'max_lift_comparison_units' else payload['config']['assessment']
        policy[field] = 0
        payload['config_fingerprint'] = digest(payload['config'])
        db.execute('UPDATE checked_metadata SET payload=?', (canonical_json(payload),))
    result = audit_checked_study(path)
    assert result['status'] == 'invalid_record' and result['verified_evaluations'] == 0


def test_checked_study_cli_normal_entry_points(tmp_path, capsys):
    path = tmp_path / 'checked.db'
    def invoke(*args, status=0):
        assert main(['checked-study', *map(str, args)]) == status
        return json.loads(capsys.readouterr().out)
    args = ['run', path, '--lift', 5, '--terms', 2, '--max-evaluations', 2, '--strategy', 'mutate']
    assert invoke(*args, '--trials', 4)['trials'] == 4
    complete = invoke(*args, '--trials', 7)
    assert complete['trials'] == 7 and complete['evaluations'] <= 2
    assert invoke('summary', path)['pareto'] == complete['pareto']
    assert invoke('trial', path, '--trial', 0)['score']['status'] == 'scored'
    assert invoke('audit', path)['status'] == 'checked'
    assert invoke('audit', path, '--max-input-bytes', 32, status=2)['status'] == 'budget_exhausted'
    assert invoke('trial', path, '--trial', 10, status=2)['status'] == 'not_found'
