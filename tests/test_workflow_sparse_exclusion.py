from copy import deepcopy
from dataclasses import replace

import pytest

from qeclang.algebra import BinaryMatrix
from qeclang.analysis.low_weight import certify_low_weight
from qeclang.archive import InMemoryEvidenceStore, make_distance_reuse_program, publish
from qeclang.catalog.published_bb import bb_translations, build_published_bb
from qeclang.codes import CSSCode
from qeclang.experiments.published_bb import BB_ASSESSMENT_LIMITS, audit_published_bb
from qeclang.io import to_dict
from qeclang.workflow import ExecutionLimits, InspectionLimits, Program, execute, inspect_run
from qeclang.workflow.artifacts import describe


def _bell(op='css.exclude_sparse', params=None):
    matrix = BinaryMatrix((3,), 2)
    code = CSSCode(matrix, matrix)
    options = {'sector': 'x', 'through': 2, 'max_steps': 20000} if params is None else params
    program = Program.from_dict({'schema': 'qeclang.program.v1', 'nodes': [
        {'id': 'code', 'op': 'css.literal', 'inputs': [], 'params': {'code': to_dict(code)}},
        {'id': 'proof', 'op': op, 'inputs': ['code'], 'params': options}], 'outputs': ['proof']})
    return code, program


def test_sparse_exclusion_uses_its_declared_algorithm_and_stabilizer_premises():
    from qeclang.analysis.syndrome_branch import branch_record_id
    c, p = _bell()
    record = execute(p)
    key = record['outputs']['proof']
    proof = record['artifacts'][key]['payload']
    assert proof['schema'] == 'qeclang.syndrome_branch.v1'
    assert proof['memberships'] == [{'operator': '0x3', 'generators': [0]}]
    assert inspect_run(p, record)['claims'][-1]['through'] == 2
    assert inspect_run(p, record, limits=InspectionLimits(max_exclusion_verify_steps=0))['status'] == 'budget_exhausted'
    missing = deepcopy(proof)
    missing['memberships'] = []
    missing['record_id'] = branch_record_id(missing)
    _, imported = _bell('css.import_exclusion', {'record': missing})
    assert execute(imported, verify_relations=False)['status'] == 'verification_failed'
    # Another sound certificate proves the same predicate but does not satisfy
    # the sparse method explicitly requested by this program.
    other = describe('exclusion', certify_low_weight(c, 'x', 2))
    record['artifacts'].pop(key)
    record['artifacts'][other['digest']] = other
    record['outputs']['proof'] = record['trace'][-1]['output'] = other['digest']
    assert inspect_run(p, record)['status'] == 'invalid_record'


def test_branch_symmetry_request_is_typed_and_checked_again_on_import():
    from qeclang.analysis.syndrome_branch import branch_record_id
    with pytest.raises(ValueError, match='bijection'):
        _bell(params={'sector': 'x', 'through': 2, 'max_steps': 5000, 'permutations': [[0, 0]]})
    with pytest.raises(ValueError, match='physical|width'):
        _bell(params={'sector': 'z', 'through': 2, 'max_steps': 5000, 'permutations': [[0]]})
    _, p = _bell(params={'sector': 'x', 'through': 2, 'max_steps': 5000, 'permutations': [[1, 0]]})
    run = execute(p)
    assert inspect_run(p, run)['status'] == 'checked'
    changed = deepcopy(run)
    old_key = changed['outputs']['proof']
    altered = deepcopy(changed['artifacts'][old_key]['payload'])
    altered['permutations'] = []
    altered['record_id'] = branch_record_id(altered)
    alternate = describe('exclusion', altered)
    del changed['artifacts'][old_key]
    changed['artifacts'][alternate['digest']] = alternate
    changed['outputs']['proof'] = changed['trace'][-1]['output'] = alternate['digest']
    check = inspect_run(p, changed)
    assert check['status'] == 'invalid_record' and 'permutations' in check['reason']
    refused = execute(p, limits=ExecutionLimits(max_exclusion_steps=0))
    proof = refused['artifacts'][refused['outputs']['proof']]['payload']
    assert proof['status'] == 'budget_exhausted' and proof['claim'] is None
    assert not inspect_run(p, refused)['claims']


def test_fresh_execution_rejects_an_incidental_proof_from_a_different_method(monkeypatch):
    import qeclang.analysis.syndrome_branch as sparse
    code, program = _bell()
    other = certify_low_weight(code, 'x', 2)
    monkeypatch.setattr(sparse, 'certify_syndrome_branch', lambda *a, **kw: other)
    run = execute(program, verify_relations=False)
    assert run['status'] == 'verification_failed' and 'method' in run['trace'][-1]['reason']


def test_published_branch_proof_survives_archive_and_reinspection():
    limits = replace(BB_ASSESSMENT_LIMITS, exclusion_method='syndrome_branch', exclusion_through=5)
    audit = audit_published_bb('bb_72', limits=limits, use_translations=True)
    assessed = audit['assessment']
    assert assessed['pauli']['lower_bound'] == assessed['pauli']['upper_bound'] == 6
    for data in assessed['sectors'].values():
        assert data['selected_exclusion']['permutations'] == bb_translations('bb_72')
    store = InMemoryEvidenceStore()
    key = publish(Program.from_dict(assessed['program']), assessed['run'], store)['bundle_id']
    code = build_published_bb('bb_72').lower()
    reuse = make_distance_reuse_program(store, key, assessed['pauli_node'], code,
                                        {'relation': 'permutation', 'permutation': list(range(code.n))})
    record = execute(reuse, limits=ExecutionLimits(max_candidates=0, max_exclusion_steps=0))
    assert inspect_run(reuse, record)['claims'][-1]['value'] == 6


@pytest.mark.parametrize('identifier,expected', [('bb_90', 10), ('bb_144', 12)])
def test_verified_sparse_coverage_meets_regional_upper_witnesses(identifier, expected):
    limits = replace(BB_ASSESSMENT_LIMITS, exclusion_method='syndrome_branch', exclusion_through=expected-1)
    result = audit_published_bb(identifier, limits=limits, use_translations=True)
    assert result['status'] == 'checked', result['reason']
    assert result['comparison']['distance'] == 'confirmed'
    assessment = result['assessment']
    assert assessment['inspection']['status'] == 'checked'
    assert [(sector['interval']['lower_bound'], sector['interval']['upper_bound'])
            for sector in assessment['sectors'].values()] == [(expected, expected)] * 2
