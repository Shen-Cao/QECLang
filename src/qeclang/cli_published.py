"""Data-only access to bicycle constructions, regional witnesses and CSS assessments."""
from dataclasses import replace
import json
from pathlib import Path

from .constructions import records
from .io import to_dict
from .workflow.json_input import JSONLimitExceeded, JSONLimits, load_json


def register_catalog(sub):
    bb = sub.add_parser('bb', help='inspect published bivariate bicycle cases')
    verbs = bb.add_subparsers(dest='bb_command', required=True)
    verbs.add_parser('list', help='list the reported Table 3 code parameters')
    show = verbs.add_parser('show', help='emit metadata, a symbolic construction, or packed CSS checks')
    show.add_argument('identifier')
    show.add_argument('--format', choices=('metadata', 'construction', 'code'), default='metadata')
    audit = verbs.add_parser('audit', help='check published ranks and finite global distance bounds')
    audit.add_argument('identifier')
    audit.add_argument('--exclusion-method', choices=('syndrome_classes', 'syndrome_branch'))
    audit.add_argument('--use-translations', action='store_true', help='verify two site translations for branch coverage')
    for parser in (show, audit):
        parser.add_argument('--max-axis', type=int)
        parser.add_argument('--max-matrix-bits', type=int)
    for name in ('exclusion-through', 'max-exclusion-steps', 'max-exclusion-bits', 'max-exclusion-indices',
                 'max-execution-verify-steps', 'max-reader-verify-steps', 'max-convention-steps',
                 'max-region', 'max-region-candidates', 'max-region-steps'):
        audit.add_argument('--' + name, type=int)


def _options(args, names):
    return {key: getattr(args, key) for key in names if getattr(args, key) is not None}


def _proof_policies(limits, args):
    """Apply explicit proof-space caps at production, execution, and inspection."""
    execution, inspection = limits.execution, limits.inspection
    artifacts = inspection.artifacts
    if args.max_exclusion_bits is not None:
        execution = replace(execution, max_exclusion_bits=args.max_exclusion_bits)
        artifacts = replace(artifacts, max_matrix_bits=args.max_exclusion_bits)
    if args.max_exclusion_indices is not None:
        execution = replace(execution, max_exclusion_indices=args.max_exclusion_indices)
        inspection = replace(inspection, max_exclusion_indices=args.max_exclusion_indices)
        artifacts = replace(artifacts, max_low_weight_indices=args.max_exclusion_indices)
    if args.max_execution_verify_steps is not None:
        execution = replace(execution, max_exclusion_verify_steps=args.max_execution_verify_steps)
    if args.max_reader_verify_steps is not None:
        inspection = replace(inspection, max_exclusion_verify_steps=args.max_reader_verify_steps)
    return replace(limits, execution=execution, inspection=replace(inspection, artifacts=artifacts))


def catalog_result(args):
    from .catalog.published_bb import bb_case, build_published_bb, published_bb_cases
    from .experiments.published_bb import BB_ASSESSMENT_LIMITS, BB_REGION_LIMITS, audit_published_bb
    if args.bb_command == 'list':
        return {'schema': 'qeclang.published_bb_list.v1', 'cases': [case.to_dict() for case in published_bb_cases()]}, 0
    case = bb_case(args.identifier)
    if args.bb_command == 'show':
        if args.format == 'metadata':
            return case.to_dict(), 0
        lift = build_published_bb(case.id)
        if args.format == 'construction':
            return records.to_dict(lift), 0
        limits = replace(BB_ASSESSMENT_LIMITS, **_options(args, ('max_axis', 'max_matrix_bits')))
        mx, mz = lift.check_counts
        if max(lift.n, mx, mz) > limits.max_axis or (mx + mz) * lift.n + mx*mz > limits.max_matrix_bits:
            return {'status': 'budget_exhausted', 'reason': 'packed code exceeds export limits'}, 2
        return to_dict(lift.lower(max_bits=limits.max_matrix_bits, max_sites=limits.max_axis, max_blocks=4)), 0
    options = _options(args, ('max_axis', 'max_matrix_bits', 'exclusion_method', 'exclusion_through', 'max_exclusion_steps',
                              'max_exclusion_bits', 'max_exclusion_indices'))
    policy = _proof_policies(replace(BB_ASSESSMENT_LIMITS, **options), args)
    regional = _options(args, ('max_region',))
    if args.max_region_candidates is not None:
        regional['max_candidates'] = args.max_region_candidates
    if args.max_region_steps is not None:
        regional['max_steps'] = args.max_region_steps
    result = audit_published_bb(case.id, limits=policy,
                                region_limits=replace(BB_REGION_LIMITS, **regional),
                                use_translations=args.use_translations, **_options(args, ('max_convention_steps',)))
    return result, 0 if result['status'] in ('checked', 'bounded') else 2


def register_evidence_commands(commands):
    from .cli_study import add_assessment_arguments
    assess = commands.add_parser('assess', help='derive inspected ranks and distance bounds for a positive CSS code')
    assess.add_argument('code', type=Path)
    assess.add_argument('--x-upper', type=Path, help='supplied X logical certificate')
    assess.add_argument('--z-upper', type=Path, help='supplied Z logical certificate')
    assess.add_argument('--site-permutations', type=Path, help='JSON site permutations to check for branch coverage')
    add_assessment_arguments(assess)
    assess.add_argument('--max-execution-verify-steps', type=int)
    assess.add_argument('--max-reader-verify-steps', type=int)
    parser = commands.add_parser('region', help='search for a logical supported on specified physical sites')
    parser.add_argument('code', type=Path, help='positive CSS code JSON')
    parser.add_argument('sites', type=Path, help='JSON array of physical site indices')
    parser.add_argument('--sector', choices=('x', 'z'), required=True)
    parser.add_argument('--emit-witness', action='store_true', help='emit only a verified portable upper witness')
    for name in ('max-axis', 'max-region', 'max-matrix-bits', 'max-candidates', 'max-steps'):
        parser.add_argument('--' + name, type=int)


def run_region(args):
    from .analysis.region import RegionSearchLimits, find_region_logical
    from .catalog.index import LookupLimitExceeded
    from .cli_catalog import _read_css
    try:
        limits = RegionSearchLimits(**_options(args, ('max_axis', 'max_region', 'max_matrix_bits',
                                                       'max_candidates', 'max_steps')))
        policy = JSONLimits(max_bytes=8_000_000, max_integer_bits=4096)
        code = _read_css(args.code, limits)
        result = find_region_logical(code, args.sector, load_json(args.sites, limits=policy), limits=limits)
        if args.emit_witness and result.get('upper_witness') is not None:
            result, ok = result['upper_witness'], True
        else:
            ok = result['status'] == 'completed' and not args.emit_witness
    except (LookupLimitExceeded, JSONLimitExceeded) as error:
        result, ok = {'status': 'budget_exhausted', 'reason': str(error)}, False
    except (ValueError, TypeError, OSError) as error:
        result, ok = {'status': 'invalid_request', 'reason': str(error)}, False
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 0 if ok else 2


def run_assessment(args):
    from .catalog.index import LookupLimitExceeded
    from .cli_catalog import _read_css
    from .cli_study import assessment_options
    from .experiments.assessment import AssessmentLimits, assess_css
    try:
        limits = _proof_policies(AssessmentLimits(**assessment_options(args)), args)
        code = _read_css(args.code, limits)
        policy = JSONLimits(max_bytes=limits.inspection.artifacts.max_bytes, max_integer_bits=4096)
        supplied = {s: load_json(path, limits=policy) for s, path in (('x', args.x_upper), ('z', args.z_upper))
                    if path is not None}
        permutations = load_json(args.site_permutations, limits=policy) if args.site_permutations is not None else None
        result = assess_css(code, limits=limits, upper_witnesses=supplied or None, site_permutations=permutations)
        ok = result['status'] in ('no_logicals', 'bounded', 'exact')
    except (LookupLimitExceeded, JSONLimitExceeded) as error:
        result, ok = {'status': 'budget_exhausted', 'reason': str(error)}, False
    except (ValueError, TypeError, OSError) as error:
        result, ok = {'status': 'invalid_request', 'reason': str(error)}, False
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 0 if ok else 2
