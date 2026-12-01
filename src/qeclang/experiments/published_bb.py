"""Check finite bicycle-code claims against their published presentations."""
from dataclasses import asdict

from qeclang.analysis.region import RegionSearchLimits, find_region_logical
from qeclang.catalog.published_bb import bb_case, bb_translations, build_published_bb, check_published_bb_convention
from qeclang.constructions.records import fingerprint, to_dict
from qeclang.provenance import runtime_provenance
from qeclang.workflow import ExecutionLimits, InspectionLimits
from .assessment import AssessmentLimits, assess_css

BB_ASSESSMENT_LIMITS = AssessmentLimits(
    max_axis=288, max_basis_bits=0, exclusion_through=5, max_exclusion_steps=20_000_000,
    execution=ExecutionLimits(max_basis_bits=0, max_exclusion_steps=0, max_candidates=0,
                              max_exclusion_verify_steps=50_000_000),
    inspection=InspectionLimits(max_exclusion_verify_steps=25_000_000),
)
BB_REGION_LIMITS = RegionSearchLimits(max_region=144, max_candidates=4095)


def compare_published_distance(case, interval):
    """Compare independently checked global endpoints with a publication claim."""
    if interval is None:
        return 'unresolved'
    low, high = interval['lower_bound'], interval['upper_bound']
    reported = case.reported_distance
    if case.distance_status == 'reported_upper_bound':
        if low > reported:
            return 'contradiction'
        return 'supports_reported_upper' if high <= reported else 'compatible_upper_bound'
    if case.distance_status != 'reported_exact':
        raise ValueError('unknown publication distance status')
    if not low <= reported <= high:
        return 'contradiction'
    return 'confirmed' if low == high else 'reported_value_in_interval'


def audit_published_bb(identifier, *, limits=BB_ASSESSMENT_LIMITS, region_limits=BB_REGION_LIMITS,
                       max_convention_steps=100_000, use_translations=False):
    """Reconstruct a Table 3 instance, search X on the left and Z on the right.

    Region budgets apply to each search. Assessment uses both supplied uppers
    when available and checks the lower evidence on the entire presentation.
    The published k and d enter the comparison only after these computations.
    """
    if not isinstance(limits, AssessmentLimits) or not isinstance(region_limits, RegionSearchLimits):
        raise TypeError('bicycle audit requires AssessmentLimits and RegionSearchLimits')
    if type(max_convention_steps) is not int or max_convention_steps < 0:
        raise ValueError('max_convention_steps must be a nonnegative integer')
    if type(use_translations) is not bool or (use_translations and limits.exclusion_method != 'syndrome_branch'):
        raise ValueError('translation coverage requires an explicit syndrome_branch assessment')
    case = bb_case(identifier)
    lift = build_published_bb(identifier)
    result = {'schema': 'qeclang.published_bb_audit.v1', 'case': case.to_dict(), 'runtime': runtime_provenance(),
              'construction': to_dict(lift), 'construction_fingerprint': fingerprint(lift),
              'seed_locality': asdict(lift.locality()),
              'limits': asdict(limits), 'region_limits_per_sector': asdict(region_limits),
              'max_convention_steps': max_convention_steps, 'use_translations': use_translations, 'convention': None,
              'regions': {}, 'assessment': None, 'comparison': {'parameters': 'unresolved', 'distance': 'unresolved'},
              'status': 'partial', 'reason': None}
    n = lift.n
    mx, mz = lift.check_counts
    if max(n, mx, mz) > limits.max_axis or (mx + mz)*n + mx*mz > limits.max_matrix_bits:
        result['reason'] = 'physical construction exceeds audit axis or matrix payload'
        return result
    code = lift.lower(max_bits=limits.max_matrix_bits, max_blocks=4, max_sites=limits.max_axis)
    check = check_published_bb_convention(identifier, code, max_sites=limits.max_axis,
                                         max_bits=limits.max_matrix_bits, max_steps=max_convention_steps)
    result['convention'] = asdict(check)
    if check.status != 'verified':
        result['reason'] = check.reason
        return result
    uppers = {}
    block = n // 2
    for sector, sites in (('x', range(block)), ('z', range(block, n))):
        row = find_region_logical(code, sector, sites, limits=region_limits)
        result['regions'][sector] = row
        if row['upper_witness'] is not None:
            uppers[sector] = row['upper_witness']
    assessment = assess_css(code, limits=limits, upper_witnesses=uppers,
                            site_permutations=bb_translations(identifier) if use_translations else None)
    result['assessment'] = assessment
    k = assessment['k']
    parameters = 'unresolved' if k is None else (
        'confirmed' if (assessment['n'], k) == (case.reported_n, case.reported_k) else 'contradiction')
    distance = compare_published_distance(case, assessment['pauli'])
    result['comparison'] = {'parameters': parameters, 'distance': distance}
    if 'contradiction' in (parameters, distance):
        result['status'] = 'contradiction'
    elif assessment['status'] in ('partial', 'budget_exhausted'):
        result['reason'] = assessment['reason'] or 'the assessment completed only a checked prefix'
    elif parameters == 'confirmed' and assessment['pauli'] is not None:
        result['status'] = 'checked' if assessment['pauli']['status'] == 'exact' else 'bounded'
    else:
        result['reason'] = assessment['reason'] or 'missing checked rank or full-distance premise'
    return result
