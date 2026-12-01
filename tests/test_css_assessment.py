"""Independent interval, budget and portable-evidence checks for CSS assessments."""
from copy import deepcopy
from dataclasses import fields, replace
import json

import pytest

from qeclang.algebra import BinaryMatrix as M
from qeclang.analysis.certificate_io import verify_certificate_record
from qeclang.analysis.low_weight import low_weight_id
from qeclang.archive import InMemoryEvidenceStore, publish
from qeclang.archive.distance_reuse import make_distance_reuse_program
from qeclang.codes import CSSCode
from qeclang.constructions import steane, toric
from qeclang.experiments.assessment import AssessmentLimits, assess_css
from qeclang.workflow import ExecutionLimits, InspectionLimits, Program, execute, inspect_run


def span(rows):
    result = {0}
    for row in rows:
        result |= {word ^ row for word in tuple(result)}
    return result


def tiny_distance(code, sector):
    same, opposite = (code.hx, code.hz) if sector == 'x' else (code.hz, code.hx)
    stabilizers = span(same.rows)
    return min(word.bit_count() for word in range(1, 1 << code.n)
               if word not in stabilizers and all((word & row).bit_count() % 2 == 0
                                                  for row in opposite.rows))


def bounds(claim):
    return claim['lower_bound'], claim['upper_bound']


def forbidden(*args, **kwargs):
    raise AssertionError('forbidden producer/allocation path was reached')


@pytest.mark.parametrize('code', [CSSCode(M((), 2), M((), 2)),
    CSSCode(M((15,), 4), M((15,), 4)),
    CSSCode(M((), 3), M((3, 6), 3)), steane()])
def test_exact_assessment_matches_literal_support_oracle(code):
    result = assess_css(code)
    assert result['status'] == 'exact' and result['stage'] == 'complete'
    assert result['assurance'] == 'independently_checked_finite_intervals'
    assert result['n'] == code.n
    assert result['k'] == code.n - result['rank_x'] - result['rank_z'] > 0
    assert result['work']['rank_records_verified'] == 2
    for sector, matrix in (('x', code.hx), ('z', code.hz)):
        assert verify_certificate_record(matrix, result['rank_certificates'][sector])
        entry = result['sectors'][sector]
        assert bounds(entry['interval']) == (tiny_distance(code, sector),) * 2
        assert verify_certificate_record(code, entry['upper_witness'])
        assert entry['interval_node'] in result['run']['outputs']
    assert bounds(result['pauli']) == (min(tiny_distance(code, s) for s in ('x', 'z')),) * 2
    program = Program.from_dict(result['program'])
    review = inspect_run(program, result['run'])
    assert review['status'] == 'checked'
    assert result['pauli_node'] in result['run']['outputs']
    assert not any(node.op in ('css.distance', 'css.exclude') for node in program.nodes)
    assert result['run']['ledger']['used']['candidates'] == 0
    assert result['run']['ledger']['used']['exclusion_steps'] == 0
    json.dumps(result, allow_nan=False)


def test_weight_four_uses_complete_v2_evidence_without_distance_enumeration(monkeypatch):
    import qeclang.analysis.distance as distance
    monkeypatch.setattr(distance, 'css_distance', forbidden)
    result = assess_css(toric(4))
    assert result['status'] == 'exact' and result['k'] == 2
    assert bounds(result['pauli']) == (4, 4)
    for entry in result['sectors'].values():
        assert entry['initial_upper'] == 4
        assert [(item['through'], item['status']) for item in entry['attempts']] == [(3, 'excluded')]
        assert entry['selected_exclusion']['schema'] == 'qeclang.low_weight.v2'
        assert bounds(entry['interval']) == (4, 4)


@pytest.mark.parametrize('code', [CSSCode(M((), 0), M((), 0)),
                                  CSSCode(M((3, 0, 3), 2), M((3,), 2))])
def test_zero_logicals_keep_only_checked_ranks_without_finite_distance(code, monkeypatch):
    import qeclang.experiments.assessment_proofs as proofs
    monkeypatch.setattr(proofs, 'css_logicals', forbidden)
    monkeypatch.setattr(proofs, 'certify_low_weight', forbidden)
    result = assess_css(code, limits=AssessmentLimits(max_basis_bits=0, max_exclusion_steps=0))
    assert result['status'] == 'no_logicals' and result['k'] == 0
    assert result['assurance'] == 'independently_checked_ranks'
    assert result['pauli'] is result['program'] is result['run'] is result['inspection'] is None
    assert result['work']['initial_witnesses_verified'] == result['work']['exclusion_calls'] == 0
    for sector, matrix in (('x', code.hx), ('z', code.hz)):
        assert verify_certificate_record(matrix, result['rank_certificates'][sector])
        assert result['sectors'][sector]['status'] == 'no_logicals'
        assert result['sectors'][sector]['interval'] is None


def test_zero_exclusion_budget_keeps_a_checked_bounded_result_and_refusal_records():
    result = assess_css(steane(), limits=AssessmentLimits(max_exclusion_steps=0))
    assert result['status'] == 'bounded' and bounds(result['pauli']) == (1, 3)
    assert result['inspection']['status'] == 'checked'
    assert result['work']['exclusion_steps'] == 0 and result['work']['exclusion_calls'] == 2
    assert result['pauli_node'] == 'witness_distance'
    for entry in result['sectors'].values():
        attempt, = entry['attempts']
        assert attempt['status'] == 'budget_exhausted'
        assert attempt['step_allowance'] == attempt['steps'] == 0
        assert attempt['record']['claim'] is None and entry['selected_exclusion'] is None
        assert bounds(entry['interval']) == (1, 3)


def test_found_witness_retries_and_both_sectors_share_one_step_budget(monkeypatch):
    import qeclang.experiments.assessment_proofs as proofs
    code = steane()
    first = proofs.certify_low_weight(code, 'x', through=3)
    retry = proofs.certify_low_weight(code, 'x', through=2)
    calls, native = [], proofs.certify_low_weight
    def recording(*args, **kwargs):
        calls.append((args[1], kwargs['through'], kwargs['max_steps']))
        return native(*args, **kwargs)
    monkeypatch.setattr(proofs, 'certify_low_weight', recording)
    allowance = first['steps'] + retry['steps']
    result = assess_css(code, limits=AssessmentLimits(max_exclusion_steps=allowance))
    assert calls == [('x', 3, allowance), ('x', 2, retry['steps']), ('z', 3, 0)]
    assert result['work']['exclusion_steps'] == allowance
    assert sum(item['steps'] for entry in result['sectors'].values() for item in entry['attempts']) == allowance
    assert bounds(result['sectors']['x']['interval']) == (3, 3)
    assert bounds(result['sectors']['z']['interval']) == bounds(result['pauli']) == (1, 3)
    assert result['status'] == 'bounded'
    result = assess_css(code, limits=AssessmentLimits(max_exclusion_steps=first['steps']))
    assert [(a['through'], a['status']) for a in result['sectors']['x']['attempts']] == [
        (3, 'found'), (2, 'budget_exhausted')]
    assert result['work']['exclusion_steps'] == first['steps']


@pytest.mark.parametrize('field,stage', [('max_axis', 'input'), ('max_matrix_bits', 'input'),
    ('max_rank_bits', 'rank'), ('max_rank_rows', 'rank')])
def test_input_and_rank_preflight_refuse_before_elimination(field, stage, monkeypatch):
    import qeclang.experiments.assessment_proofs as proofs
    code = steane()
    monkeypatch.setattr(proofs, 'certify_rank', forbidden)
    result = assess_css(code, limits=replace(AssessmentLimits(), **{field: 0}))
    assert result['status'] == 'budget_exhausted' and result['stage'] == stage
    assert result['k'] is result['rank_x'] is result['rank_z'] is None
    assert result['work']['rank_records_verified'] == 0
    assert result['program'] is result['pauli'] is None


def test_huge_zero_check_axes_cannot_bypass_rank_row_allocation_cap(monkeypatch):
    import qeclang.experiments.assessment_proofs as proofs
    code = CSSCode(M((), 10**9), M((), 10**9))
    monkeypatch.setattr(M, 'transpose', forbidden)
    monkeypatch.setattr(proofs, 'certify_rank', forbidden)
    result = assess_css(code, limits=AssessmentLimits(max_axis=10**9, max_matrix_bits=0,
                                                     max_rank_bits=0, max_rank_rows=100))
    assert result['status'] == 'budget_exhausted' and result['stage'] == 'rank'
    assert result['work']['input_matrix_bits'] == result['work']['rank_proxy_bits'] == 0
    assert result['work']['rank_proxy_rows'] == 2 * 10**9
    assert result['k'] is None


def test_basis_preflight_retains_checked_ranks_without_allocating_logical_basis(monkeypatch):
    import qeclang.experiments.assessment_proofs as proofs
    monkeypatch.setattr(proofs, 'css_logicals', forbidden)
    result = assess_css(steane(), limits=AssessmentLimits(max_basis_bits=0))
    assert result['status'] == 'partial' and result['stage'] == 'upper_basis'
    assert (result['rank_x'], result['rank_z'], result['k']) == (3, 3, 1)
    assert result['pauli'] is result['program'] is None


def test_second_bad_rank_record_never_releases_partial_dimension(monkeypatch):
    import qeclang.experiments.assessment_proofs as proofs
    native, seen = proofs.verify_certificate_record, []
    def check(source, record, **kwargs):
        if record['kind'] == 'binary_rank':
            seen.append(record)
            return len(seen) < 2 and native(source, record, **kwargs)
        return native(source, record, **kwargs)
    monkeypatch.setattr(proofs, 'verify_certificate_record', check)
    result = assess_css(steane())
    assert result['status'] == 'partial' and result['stage'] == 'rank'
    assert result['k'] is result['rank_x'] is result['rank_z'] is None
    assert result['work']['rank_records_verified'] == 1
    assert result['rank_certificates']['x'] is not None and result['rank_certificates']['z'] is None


def test_reader_refusal_releases_no_interval_even_when_execution_completed():
    result = assess_css(steane(), limits=AssessmentLimits(inspection=InspectionLimits(max_certificates=0)))
    assert result['status'] == 'partial' and result['run']['status'] == 'completed'
    assert result['inspection']['status'] == 'budget_exhausted'
    assert result['pauli'] is None and all(entry['interval'] is None for entry in result['sectors'].values())
    assert result['assurance'] == 'no_checked_distance_claim'


def test_execution_refusal_retains_independently_checked_baseline_prefix():
    result = assess_css(steane(), limits=AssessmentLimits(
        execution=ExecutionLimits(max_exclusion_verify_steps=0)))
    assert result['status'] == 'partial' and result['run']['status'] == 'budget_exhausted'
    assert result['inspection']['status'] == 'checked_prefix'
    assert result['run']['trace'][-1]['node'] == 'x_exclusion'
    assert bounds(result['pauli']) == (1, 3) and result['pauli_node'] == 'witness_distance'
    assert result['assurance'] == 'independently_checked_finite_intervals'
    assert not any(c['predicate'] == 'nontrivial_weight_exclusion' for c in result['inspection']['claims'])


def test_rehashed_producer_forgery_cannot_promote_a_checked_interval(monkeypatch):
    import qeclang.experiments.assessment_proofs as proofs
    native = proofs.certify_low_weight
    def forged(*args, **kwargs):
        record = deepcopy(native(*args, **kwargs))
        record.update(status='excluded', memberships=[], witness=None,
                      claim={'predicate': 'nontrivial_weight_exclusion', 'through': kwargs['through']}, reason=None)
        record['record_id'] = low_weight_id(record)
        return record
    monkeypatch.setattr(proofs, 'certify_low_weight', forged)
    result = assess_css(steane())
    assert result['status'] == 'partial' and result['run']['status'] == 'verification_failed'
    assert result['inspection']['status'] == 'checked_prefix'
    assert bounds(result['pauli']) == (1, 3)
    assert result['pauli_node'] == 'witness_distance'
    assert all(entry['interval']['lower_bound'] == 1 for entry in result['sectors'].values())


@pytest.mark.parametrize('budget', [0, 131, 1000000])
def test_assessment_program_is_archivable_and_reusable_without_production(budget, monkeypatch):
    import qeclang.experiments.assessment_proofs as proofs
    import qeclang.workflow.operations as operations
    code = steane()
    result = assess_css(code, limits=AssessmentLimits(max_exclusion_steps=budget))
    program = Program.from_dict(result['program'])
    store = InMemoryEvidenceStore()
    key = publish(program, result['run'], store)['bundle_id']
    monkeypatch.setattr(proofs, 'certify_rank', forbidden)
    monkeypatch.setattr(proofs, 'certify_low_weight', forbidden)
    monkeypatch.setattr(operations, 'css_distance', forbidden)
    monkeypatch.setattr(operations, 'certify_css_logical', forbidden)
    for name in ('rank', 'solve', 'rref', 'row_basis', 'nullspace', 'contains'):
        monkeypatch.setattr(M, name, forbidden)
    for selected, expected in [(result['pauli_node'], result['pauli']),
                               (result['sectors']['x']['interval_node'], result['sectors']['x']['interval'])]:
        reused = make_distance_reuse_program(store, key, selected, code,
                                             {'relation': 'permutation', 'permutation': list(range(code.n))})
        run = execute(reused, limits=ExecutionLimits(max_candidates=0, max_basis_bits=0, max_exclusion_steps=0))
        review = inspect_run(reused, run)
        assert run['status'] == 'completed' and review['status'] == 'checked'
        claim = run['artifacts'][run['outputs']['transported_distance']]['payload']
        assert claim == expected


@pytest.mark.parametrize('value', [-1, True, 1.5])
def test_scalar_limits_are_plain_nonnegative_integers(value):
    for item in fields(AssessmentLimits):
        if item.name not in ('execution', 'inspection'):
            with pytest.raises(ValueError):
                replace(AssessmentLimits(), **{item.name: value})


def test_invalid_source_policies_and_noncommuting_forged_input_are_rejected():
    with pytest.raises(TypeError):
        assess_css(M((), 0))
    with pytest.raises(TypeError):
        assess_css(steane(), limits={})
    for name in ('execution', 'inspection'):
        with pytest.raises(TypeError):
            replace(AssessmentLimits(), **{name: {}})
    code = CSSCode(M((), 2), M((), 2))
    object.__setattr__(code, 'hx', M((1,), 2))
    object.__setattr__(code, 'hz', M((1,), 2))
    with pytest.raises(ValueError, match='commute'):
        assess_css(code)
