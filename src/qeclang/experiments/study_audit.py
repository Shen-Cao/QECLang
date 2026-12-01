"""Reassess one saved study trial under current, independent finite-code limits."""
from dataclasses import asdict

from qeclang.analysis.certificate_io import presentation_fingerprint
from qeclang.constructions.records import ConstructionLimits, fingerprint, from_dict
from qeclang.provenance import runtime_provenance
from qeclang.workflow.lift_relations import check_lift, comparison_units
from qeclang.workflow.relations import RelationError
from .assessment import AssessmentLimits, assess_css
from .study_comparison import compare_study_claims
from .study_trial import read_trial


def audit_trial(path, trial, *, limits=AssessmentLimits(), max_input_bytes=4_000_000,
                max_lift_comparison_units=1_000_000):
    """Audit a saved scalar cyclic proposal without writing to its database.

    Exact ranks and finite distance premises come from the reconstructed code.
    Historical source, method and work counts stay attached to the original row.
    """
    if not isinstance(limits, AssessmentLimits):
        raise TypeError('limits must be AssessmentLimits')
    if type(max_lift_comparison_units) is not int or max_lift_comparison_units < 0:
        raise ValueError('max_lift_comparison_units must be a nonnegative integer')
    origin, stored = read_trial(path, trial, max_bytes=max_input_bytes)
    base = {'schema': 'qeclang.study_audit.v1', 'trial': trial, 'origin': origin,
            'stored': stored, 'runtime': runtime_provenance(), 'limits': asdict(limits),
            'max_input_bytes': max_input_bytes, 'max_lift_comparison_units': max_lift_comparison_units,
            'scope': 'scalar_cyclic_construction_ranks_and_finite_css_sector_distances'}
    lift = origin['config']['lift']
    # The saved v1 study grammar has two scalar seeds, n=2L and L rows per sector.
    if 2 * lift > limits.max_axis or 5 * lift * lift > limits.max_matrix_bits:
        return {**base, 'status': 'unresolved', 'reason': 'packed construction exceeds audit dimensions or bits',
                'lowering': {'status': 'budget_exhausted', 'units': 0}, 'assessment': None, 'comparison': None}
    construction = from_dict(origin['construction'], limits=ConstructionLimits(
        max_factors=1, max_order=limits.max_axis, max_group_size=limits.max_axis,
        max_sites=limits.max_axis, max_rows=1, max_columns=1, max_entries=2,
        max_exponent=limits.max_axis, max_terms=2 * lift))
    if fingerprint(construction) != origin['construction_fingerprint']:
        raise ValueError('saved construction differs from the canonical decoded seed')
    work = comparison_units(construction)
    if work > max_lift_comparison_units:
        return {**base, 'status': 'unresolved', 'reason': 'checking the regular action exceeds its comparison budget',
                'lowering': {'status': 'budget_exhausted', 'units': 0, 'requested': work},
                'assessment': None, 'comparison': None}
    code = construction.lower(max_bits=limits.max_matrix_bits, max_blocks=4, max_sites=limits.max_axis)
    try:
        guarantees = check_lift(construction, code)
    except RelationError as error:
        return {**base, 'status': 'unresolved', 'reason': str(error), 'assessment': None, 'comparison': None,
                'lowering': {'status': 'verification_failed', 'units': work}}
    lowering = {'status': 'checked', 'units': work, 'source': origin['construction_fingerprint'],
                'target': presentation_fingerprint(code), 'guarantees': list(guarantees)}
    assessment = assess_css(code, limits=limits)
    comparison = compare_study_claims(code, stored, assessment)
    return {**base, 'status': comparison['status'], 'reason': assessment.get('reason'),
            'lowering': lowering, 'assessment': assessment, 'comparison': comparison}
