from copy import deepcopy
from pathlib import Path
from runpy import run_path

import pytest

from qeclang.algebra import BinaryMatrix
from qeclang.analysis.low_weight import certify_low_weight, low_weight_id
from qeclang.archive import InMemoryEvidenceStore, publish, make_distance_reuse_program
from qeclang.codes import CSSCode
from qeclang.constructions import toric
from qeclang.experiments.assessment import AssessmentLimits, assess_css
from qeclang.io import to_dict
from qeclang.workflow import ExecutionLimits, InspectionLimits, Program, execute, inspect_run
from qeclang.workflow.artifacts import describe
from qeclang.workflow.import_artifact import ImportLimits, import_artifact
from qeclang.workflow.low_weight_payload import membership_rows_fit


def _import(source, proof):
    return Program.from_dict({'schema': 'qeclang.program.v1', 'nodes': [
        {'id': 's', 'op': 'css.literal', 'inputs': [], 'params': {'code': to_dict(source)}},
        {'id': 'e', 'op': 'css.import_exclusion', 'inputs': ['s'], 'params': {'record': proof}}],
        'outputs': ['e']})


def test_v3_artifact_shape_and_reader_regenerate_the_higher_weight_obligations():
    source = CSSCode(BinaryMatrix.identity(6), BinaryMatrix((), 6))
    record = certify_low_weight(source, 'x', 5)
    assert record['schema'] == 'qeclang.low_weight.v3' and len(record['memberships']) == 41
    portable = import_artifact(describe('exclusion', record), 'exclusion', limits=ImportLimits(max_axis=6))
    program = _import(source, portable)
    inspected = inspect_run(program, execute(program))
    assert inspected['status'] == 'checked' and inspected['claims'][-1]['through'] == 5
    assert inspected['claims'][-1]['predicate'] == 'nontrivial_weight_exclusion'
    missing = deepcopy(portable)
    missing['memberships'].pop()
    missing['record_id'] = low_weight_id(missing)
    assert execute(_import(source, missing), verify_relations=False)['status'] == 'verification_failed'
    with pytest.raises(ValueError, match='membership row count'):
        _import(source, dict(record, memberships=[[]] * 42))


def test_shape_bounds_stop_at_actual_certificate_size():
    assert membership_rows_fit(6, 5, 41) and not membership_rows_fit(6, 5, 42)
    assert not membership_rows_fit(0, 9, 1)
    assert membership_rows_fit(1 << 100, 1 << 200, 15)
    assert membership_rows_fit(100_000, 100_000, 0)


def test_higher_weight_assessment_and_archive_reuse():
    c = toric(5)
    assessment = assess_css(c, limits=AssessmentLimits(exclusion_through=4))
    assert assessment['status'] == 'exact' and assessment['pauli']['upper_bound'] == 5
    assert all(sector['selected_exclusion']['schema'] == 'qeclang.low_weight.v3'
               for sector in assessment['sectors'].values())
    store = InMemoryEvidenceStore()
    p = Program.from_dict(assessment['program'])
    key = publish(p, assessment['run'], store)['bundle_id']
    reuse = make_distance_reuse_program(store, key, assessment['pauli_node'], c,
                                        {'relation': 'permutation', 'permutation': list(range(c.n))})
    run = execute(reuse, limits=ExecutionLimits(max_candidates=0, max_exclusion_steps=0))
    assert inspect_run(reuse, run)['claims'][-1]['value'] == 5


def test_verified_upper_can_avoid_unnecessary_half_support_table():
    free = CSSCode(BinaryMatrix((), 3), BinaryMatrix((), 3))
    result = assess_css(free, limits=AssessmentLimits(exclusion_through=100, max_exclusion_steps=0))
    assert result['status'] == 'exact' and result['pauli']['upper_bound'] == 1
    assert result['work']['exclusion_calls'] == result['work']['exclusion_steps'] == 0
    for bad in (0, True, 1 << 4096):
        with pytest.raises(ValueError, match='exclusion_through'):
            AssessmentLimits(exclusion_through=bad)


def test_toric_six_example_inspects_the_actual_symbolic_lowering_and_odd_layer():
    example = Path(__file__).parents[1] / 'examples/toric_distance_program.py'
    program = run_path(str(example))['build_program'](6)
    run = execute(program, limits=ExecutionLimits(max_candidates=0, max_exclusion_steps=4_000_000,
                                                  max_exclusion_verify_steps=4_000_000))
    assert run['status'] == 'completed' and run['ledger']['used']['candidates'] == 0
    review = inspect_run(program, run, limits=InspectionLimits(max_exclusion_verify_steps=4_000_000))
    assert review['status'] == 'checked'
    assert [(c['sector'], c['value']) for c in review['claims'] if c['predicate'] == 'logical_distance'] == [
        ('pauli', 6)]
