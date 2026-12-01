from dataclasses import replace
from hashlib import sha256
import json
import sqlite3

import pytest

from qeclang.cli import main
from qeclang.experiments.study import StudyConfig, run_study
from qeclang.experiments.study_trial import StudyTrialNotFound, read_trial
from qeclang.workflow.json_input import JSONLimitExceeded


def _study(path, terms=2):
    run_study(path, StudyConfig(lift=5, terms=terms, seed=7, max_weight=0, max_candidates=0),
              target_trials=2)


def _alter(path, change):
    with sqlite3.connect(path) as db:
        key, cell = db.execute('SELECT cache_key,evaluation_json FROM evaluations LIMIT 1').fetchone()
        stored = json.loads(cell)
        change(stored)
        db.execute('UPDATE evaluations SET evaluation_json=? WHERE cache_key=?', (json.dumps(stored), key))
        return db.execute('SELECT trial FROM trials WHERE cache_key=? ORDER BY trial LIMIT 1', (key,)).fetchone()[0]


def test_snapshot_bounds_and_trial_identity(tmp_path, monkeypatch):
    import qeclang.experiments.study_trial as reader
    path = tmp_path / 's.sqlite'
    _study(path)
    initial = sha256(path.read_bytes()).digest()
    origin, stored = read_trial(path, 0, max_bytes=100_000)
    assert origin['construction_fingerprint'] == stored['parameters']['construction_fingerprint']
    assert read_trial(path, 0, max_bytes=origin['selected_bytes']) == (origin, stored)
    with pytest.raises(StudyTrialNotFound):
        read_trial(path, 7, max_bytes=100_000)
    def forbidden(*args, **kwargs):
        raise AssertionError('oversized database cells reached the JSON decoder')
    monkeypatch.setattr(reader, 'loads_json', forbidden)
    with pytest.raises(JSONLimitExceeded):
        read_trial(path, 0, max_bytes=origin['selected_bytes'] - 1)
    assert sha256(path.read_bytes()).digest() == initial


def test_fingerprint_bindings_and_proposal_are_checked(tmp_path):
    path = tmp_path / 's.sqlite'
    _study(path)
    with sqlite3.connect(path) as db:
        db.execute("UPDATE trials SET proposal_json='{}' WHERE trial=0")
    with pytest.raises(ValueError, match='supports'):
        read_trial(path, 0, max_bytes=100_000)
    with sqlite3.connect(path) as db:
        db.execute('UPDATE evaluations SET construction_fingerprint=?', ('0' * 64,))
    with pytest.raises(ValueError, match='fingerprints'):
        read_trial(path, 1, max_bytes=100_000)


def test_size_admission_requires_physical_tables_and_unique_metadata(tmp_path):
    path = tmp_path / 's.sqlite'
    _study(path)
    with sqlite3.connect(path) as db:
        db.execute('ALTER TABLE metadata RENAME TO original')
        db.execute('CREATE VIEW metadata AS SELECT * FROM original')
    with pytest.raises(ValueError, match='physical'):
        read_trial(path, 0, max_bytes=100_000)
    with sqlite3.connect(path) as db:
        db.execute('DROP VIEW metadata')
        db.execute('CREATE TABLE metadata AS SELECT * FROM original')
        db.execute("INSERT INTO metadata SELECT * FROM original WHERE key='schema'")
    with pytest.raises(ValueError, match='exactly once'):
        read_trial(path, 0, max_bytes=100_000)


def test_audit_cli_and_current_limits(tmp_path, capsys):
    from qeclang.experiments.assessment import AssessmentLimits
    from qeclang.experiments.study_audit import audit_trial

    path = tmp_path / 'study.sqlite'
    _study(path, terms=1)
    digest = sha256(path.read_bytes()).digest()
    args = ['study-audit', str(path), '--trial']
    assert main(args + ['0']) == 0
    checked = json.loads(capsys.readouterr().out)
    assert checked['status'] == 'consistent' and checked['assessment']['status'] == 'no_logicals'
    assert checked['assessment']['k'] == 0 and checked['assessment']['pauli'] is None
    assert checked['comparison']['sectors']['x']['status'] == 'no_logicals'
    assert main(args + ['8']) == 2
    assert json.loads(capsys.readouterr().out)['status'] == 'not_found'
    assert main(args + ['0', '--max-input-bytes', '1']) == 2
    assert json.loads(capsys.readouterr().out)['status'] == 'budget_exhausted'
    small = audit_trial(path, 0, limits=replace(AssessmentLimits(), max_axis=9))
    assert small['status'] == 'unresolved' and small['assessment'] is None
    assert sha256(path.read_bytes()).digest() == digest
    missing = tmp_path / 'absent.sqlite'
    assert main(['study-audit', str(missing), '--trial', '0']) == 2 and not missing.exists()


def test_regular_action_is_checked_before_issuing_any_code_claim(tmp_path, monkeypatch):
    from qeclang.constructions import LiftedProduct
    from qeclang.algebra import BinaryMatrix
    from qeclang.codes import CSSCode
    from qeclang.experiments.study_audit import audit_trial

    path = tmp_path / 's.sqlite'
    _study(path)
    def forbidden(*args, **kwargs):
        raise AssertionError('physical expansion should not run without verification allowance')
    with monkeypatch.context() as patch:
        patch.setattr(LiftedProduct, 'lower', forbidden)
        refused = audit_trial(path, 0, max_lift_comparison_units=0)
        assert refused['lowering']['status'] == 'budget_exhausted' and refused['assessment'] is None
    checks = BinaryMatrix((0,) * 5, 10)
    monkeypatch.setattr(LiftedProduct, 'lower', lambda *a, **kw: CSSCode(checks, checks))
    invalid = audit_trial(path, 0)
    assert invalid['status'] == 'unresolved' and invalid['lowering']['status'] == 'verification_failed'
    assert invalid['assessment'] is None and invalid['comparison'] is None


@pytest.mark.parametrize('change,field', [
    (lambda e: e['parameters'].update(k=3), 'k'),
    (lambda e: e['logical_witnesses']['x'].update(dual=0), 'x'),
])
def test_tampered_claim_is_not_hidden_by_an_independent_result(tmp_path, change, field):
    from qeclang.experiments.study_audit import audit_trial
    path = tmp_path / 'study.sqlite'
    _study(path)
    trial = _alter(path, change)
    result = audit_trial(path, trial)
    assert result['status'] == 'contradiction'
    section = 'parameters' if field == 'k' else 'sectors'
    assert result['comparison'][section][field]['status'] == 'contradiction'
    assert result['assessment']['k'] == 2


def test_interval_comparison_requires_entailment_for_checked_agreement():
    from qeclang.experiments.study_comparison import _interval_status
    assert _interval_status([1, 4], [2, 3]) == 'checked_refinement'
    assert _interval_status([3, 3], [1, 4]) == 'reported_refinement'
    assert _interval_status([1, 3], [2, 4]) == 'overlap_only'
    assert _interval_status([1, 2], [3, 4]) == 'contradiction'
    assert _interval_status([2, 4], [2, 4]) == 'same_interval'


def test_claim_of_exactness_remains_open_when_only_its_upper_is_verified(tmp_path):
    from qeclang.experiments.assessment import AssessmentLimits
    from qeclang.experiments.study_audit import audit_trial
    path = tmp_path / 'study.sqlite'
    _study(path)
    with sqlite3.connect(path) as db:
        key, raw = db.execute('SELECT cache_key,evaluation_json FROM trials JOIN evaluations USING(cache_key) '
                              'WHERE trial=0').fetchone()
        saved = json.loads(raw)
        assert saved['distance_x']['upper_bound'] == 2
        saved['distance_x'].update(status='exact', lower_bound=2)
        db.execute('UPDATE evaluations SET evaluation_json=? WHERE cache_key=?', (json.dumps(saved), key))
    result = audit_trial(path, 0, limits=AssessmentLimits(max_exclusion_steps=0))
    assert result['status'] == 'unresolved'
    sector = result['comparison']['sectors']['x']
    assert sector['stored_witness'] == 'verified' and sector['reported'] == [2, 2]
    assert sector['checked'][0] == 1 and sector['status'] == 'reported_refinement'


def test_new_checked_result_can_coexist_with_a_historical_backend_refusal(tmp_path):
    from qeclang.experiments.study_audit import audit_trial
    path = tmp_path / 'even.sqlite'
    run_study(path, StudyConfig(lift=4, terms=0, backend='crt'), target_trials=1)
    row = audit_trial(path, 0)
    assert row['stored']['parameters']['status'] == 'unsupported'
    assert row['status'] == 'unresolved' and row['comparison']['sectors']['x']['status'] == 'not_reported'
    assert row['assessment']['k'] == 8 and row['assessment']['pauli']['upper_bound'] == 1


def test_refusal_cannot_retain_an_exact_rank_claim(tmp_path):
    from qeclang.experiments.study_audit import audit_trial
    path = tmp_path / 's.sqlite'
    _study(path)
    trial = _alter(path, lambda e: e['parameters'].update(status='budget_exhausted'))
    row = audit_trial(path, trial)
    assert row['status'] == 'contradiction' and row['comparison']['record_issues']


def test_verified_stored_witness_can_tighten_a_fresh_upper(tmp_path):
    from qeclang.constructions.records import from_dict
    from qeclang.experiments.study_comparison import compare_study_claims
    path = tmp_path / 's.sqlite'
    _study(path)
    origin, stored = read_trial(path, 0, max_bytes=100_000)
    code = from_dict(origin['construction']).lower()
    checked = {'n': code.n, 'k': code.k, 'rank_x': code.hx.rank(), 'rank_z': code.hz.rank(),
               'sectors': {s: {'interval': {'lower_bound': 1, 'upper_bound': 3}} for s in ('x', 'z')}}
    result = compare_study_claims(code, stored, checked)
    assert result['status'] == 'consistent'
    for sector in result['sectors'].values():
        assert sector['interval_relation'] == 'reported_refinement' and sector['checked'] == [1, 3]
        assert sector['status'] == 'witness_supported' and sector['joint_checked'] == [1, 2]
