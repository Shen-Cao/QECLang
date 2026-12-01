from copy import deepcopy
from pathlib import Path

import pytest

from qeclang.algebra import BinaryMatrix
from qeclang.analysis import low_weight
from qeclang.analysis.certificates import certify_rank, verify_rank
from qeclang.archive import InMemoryEvidenceStore, make_distance_reuse_program, publish
from qeclang.codes import CSSCode
from qeclang.constructions import toric
from qeclang.io import to_dict
from qeclang.transforms import permute_qubits
from qeclang.workflow import ExecutionLimits, InspectionLimits, Program, execute, inspect_run
from qeclang.workflow.artifacts import describe
from qeclang.workflow.import_artifact import ImportLimits, import_artifact


EXAMPLE = Path(__file__).parents[1] / 'examples/programs/exact_toric_4.json'


def test_toric_example_and_archive_hold_exact_four_without_search_at_read_time(monkeypatch):
    import qeclang.workflow.operations as operations
    program = Program.load(EXAMPLE)
    record = execute(program, limits=ExecutionLimits(max_candidates=0))
    assert record['status'] == 'completed' and record['ledger']['used']['candidates'] == 0
    source = toric(4)
    ranks = [certify_rank(matrix) for matrix in (source.hx, source.hz)]
    assert [proof.rank for proof in ranks] == [15, 15]

    def forbidden(*_args, **_kwargs):
        raise AssertionError('reader called a distance producer or generic elimination')

    monkeypatch.setattr(operations, 'css_distance', forbidden)
    monkeypatch.setattr(low_weight, 'certify_low_weight', forbidden)
    for method in ('rank', 'row_basis', 'solve', 'nullspace', 'rref'):
        monkeypatch.setattr(BinaryMatrix, method, forbidden)
    assert all(verify_rank(matrix, proof) for matrix, proof in zip((source.hx, source.hz), ranks))
    inspection = inspect_run(program, record)
    assert inspection['status'] == 'checked'
    intervals = [c for c in inspection['claims'] if c['predicate'] in ('sector_distance', 'logical_distance')]
    assert {(c['sector'], c['value']) for c in intervals} == {('x', 4), ('z', 4), ('pauli', 4)}
    refused = inspect_run(program, record, limits=InspectionLimits(max_exclusion_verify_steps=0))
    assert refused['status'] == 'budget_exhausted'
    assert all(c['predicate'] != 'logical_distance' for c in refused['claims'])
    store = InMemoryEvidenceStore()
    key = publish(program, record, store)['bundle_id']
    permutation = list(range(1, source.n)) + [0]
    target = permute_qubits(source, permutation)
    reuse = make_distance_reuse_program(store, key, 'distance', target,
                                        {'relation': 'permutation', 'permutation': permutation})
    reused = execute(reuse, limits=ExecutionLimits(max_candidates=0, max_exclusion_steps=0, max_basis_bits=0))
    assert reused['status'] == 'completed'
    assert inspect_run(reuse, reused)['claims'][-1]['value'] == 4


def _import_program(source, record):
    return Program.from_dict({'schema': 'qeclang.program.v1', 'nodes': [
        {'id': 'code', 'op': 'css.literal', 'inputs': [], 'params': {'code': to_dict(source)}},
        {'id': 'low', 'op': 'css.import_exclusion', 'inputs': ['code'], 'params': {'record': record}}
    ], 'outputs': ['low']})


def test_weight_three_logical_supplies_only_an_upper_bound():
    data = Program.load(EXAMPLE.with_name('exact_steane.json')).to_dict()
    code = data['nodes'][0]
    proof = {'id': 'low', 'op': 'css.exclude', 'inputs': [code['id']],
             'params': {'sector': 'x', 'through': 3, 'max_steps': 100_000}}
    program = Program.from_dict({'schema': data['schema'], 'nodes': [code, proof], 'outputs': ['low']})
    checked = inspect_run(program, execute(program))
    assert checked['status'] == 'checked'
    assert [(c['predicate'], c['bound']) for c in checked['claims']] == [('distance_upper_bound', 3)]


def test_quadratic_membership_count_survives_artifact_and_workflow_import():
    width = 15
    h = BinaryMatrix(tuple(sum(((i >> bit) & 1) << (i - 1) for i in range(1, 16))
                           for bit in range(4)), width)
    source = CSSCode(h.nullspace(), h)
    proof = low_weight.certify_low_weight(source, 'x', through=3)
    assert proof['schema'] == 'qeclang.low_weight.v2' and len(proof['memberships']) == 35
    portable = import_artifact(describe('exclusion', proof), 'exclusion', limits=ImportLimits(max_axis=width))
    program = _import_program(source, portable)
    checked = inspect_run(program, execute(program))
    assert checked['status'] == 'checked'
    assert [(c['predicate'], c['through']) for c in checked['claims']] == [('nontrivial_weight_exclusion', 3)]
    missing = deepcopy(portable)
    missing['memberships'].pop()
    missing['record_id'] = low_weight.low_weight_id(missing)
    altered = _import_program(source, missing)
    assert execute(altered, verify_relations=False)['status'] == 'verification_failed'
    for version, through in [('qeclang.low_weight.v1', 3), ('qeclang.low_weight.v2', 2)]:
        changed = dict(portable, schema=version, through=through,
                       claim=dict(portable['claim'], through=through))
        with pytest.raises(ValueError, match='schema'):
            _import_program(source, changed)
    overlong = dict(portable, memberships=[[]] * (width + 35 + 1))
    with pytest.raises(ValueError, match='membership row count'):
        _import_program(source, overlong)
