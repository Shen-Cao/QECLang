from copy import deepcopy
import json
import sqlite3

import pytest

from qeclang.cli import main
from qeclang.constructions import records
from qeclang.experiments.study import StudyConfig, run_study
from qeclang.experiments.study_audit import audit_trial
from qeclang.experiments.study_trial import read_trial, read_trial_seed
from qeclang.io import to_dict
from qeclang.workflow import Program, execute, inspect_run
from qeclang.workflow.json_input import JSONLimitExceeded


def _inputs(tmp_path):
    database = tmp_path / 'study.sqlite'
    run_study(database, StudyConfig(lift=5, terms=2, seed=7), target_trials=1)
    origin, _ = read_trial(database, 0, max_bytes=100_000)
    target = deepcopy(origin['construction'])
    for key, shift in [('a', 3), ('b', 1)]:
        terms = target[key]['entries'][0][0]
        target[key]['entries'][0][0] = sorted([[(2 * site + shift) % 5] for [site] in terms])
    manifest = tmp_path / 'target.json'
    manifest.write_text(json.dumps(target))
    return database, manifest, target


def test_normalize_manifest_and_compare_with_saved_trial(tmp_path, capsys, monkeypatch):
    from qeclang.constructions import LiftedProduct
    db, target, _ = _inputs(tmp_path)
    def forbidden(*args, **kwargs):
        raise AssertionError('symbolic normalization must not expand a binary check matrix')
    with monkeypatch.context() as guard:
        guard.setattr(LiftedProduct, 'lower', forbidden)
        assert main(['orbit', str(db), '--source-trial', '0', '--emit-construction']) == 0
    normalized = json.loads(capsys.readouterr().out)
    assert normalized['schema'] == records.SCHEMA and records.from_dict(normalized).n == 10
    assert main(['orbit', str(target), '--emit-construction']) == 0
    assert json.loads(capsys.readouterr().out) == normalized
    args = ['orbit', str(target), str(db), '--target-trial', '0']
    assert main(args) == 0
    match = json.loads(capsys.readouterr().out)
    assert match['status'] == 'matched'
    assert main(args + ['--max-steps', str(match['steps']), '--emit-relation']) == 2
    assert json.loads(capsys.readouterr().out)['stage'] == 'physical_relation'
    assert main(['orbit', str(db), '--source-trial', '0', '--target-trial', '0']) == 0
    assert json.loads(capsys.readouterr().out)['status'] == 'matched'
    assert main(args + ['--max-steps', '0']) == 2
    assert json.loads(capsys.readouterr().out)['status'] == 'unresolved'
    assert main(args + ['--emit-relation', '--max-relation-work', '0']) == 2
    stopped = json.loads(capsys.readouterr().out)
    assert stopped['stage'] == 'physical_relation' and stopped['comparison']['status'] == 'matched'


def test_orbit_export_transports_checked_trial_distance(tmp_path, capsys):
    db, target, manifest = _inputs(tmp_path)
    args = ['orbit', str(db), str(target), '--source-trial', '0', '--emit-relation']
    assert main(args) == 0
    relation = json.loads(capsys.readouterr().out)
    assert relation['schema'] == 'qeclang.css_metric_relation.v1'
    assessed = audit_trial(db, 0)['assessment']

    def write(name, data):
        path = tmp_path / name
        path.write_text(json.dumps(data))
        return str(path)

    archive = str(tmp_path / 'evidence.sqlite')
    assert main(['archive', 'put', archive, write('program.json', assessed['program']),
                 write('run.json', assessed['run'])]) == 0
    key = json.loads(capsys.readouterr().out)['bundle_id']
    target_code = records.from_dict(manifest).lower()
    assert main(['archive', 'reuse-distance', archive, key, assessed['pauli_node'],
                 write('code.json', to_dict(target_code)), write('maps.json', relation)]) == 0
    program = Program.from_dict(json.loads(capsys.readouterr().out))
    checked = inspect_run(program, execute(program))
    assert checked['status'] == 'checked'
    assert checked['claims'][-1]['value'] == assessed['pauli']['upper_bound'] == 2


def test_different_affine_orbit_cannot_emit_a_metric_proof(tmp_path, capsys):
    db, target, manifest = _inputs(tmp_path)
    manifest['a']['entries'][0][0] = [[0]]
    target.write_text(json.dumps(manifest))
    args = ['orbit', str(db), str(target), '--source-trial', '0']
    assert main(args) == 0
    result = json.loads(capsys.readouterr().out)
    assert result['status'] == 'different_orbits' and result['action'] is None
    assert main(args + ['--emit-relation']) == 2
    assert json.loads(capsys.readouterr().out)['status'] == 'different_orbits'


def test_symbolic_study_lookup_does_not_read_the_distance_report(tmp_path, capsys):
    db, _, _ = _inputs(tmp_path)
    seed = read_trial_seed(db, 0, max_bytes=100_000)
    with sqlite3.connect(db) as connection:
        connection.execute('UPDATE evaluations SET evaluation_json=?', ('x' * 50_000,))
    with pytest.raises(JSONLimitExceeded):
        read_trial(db, 0, max_bytes=seed['selected_bytes'])
    assert main(['orbit', str(db), '--source-trial', '0', '--max-input-bytes', str(seed['selected_bytes'])]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result['status'] == 'canonical' and result['source'] == seed['construction_fingerprint']
