"""Run, resume and inspect checked scalar-cyclic selection studies."""
from dataclasses import replace
import json
import sqlite3

from .cli_study import add_assessment_arguments, assessment_options
from .constructions.cyclic_affine import AffineLimits
from .experiments.assessment import AssessmentLimits
from .experiments.checked_study import CheckedStudyConfig, read_checked_study, read_checked_trial, run_checked_study
from .experiments.checked_study_audit import StudyReplayLimits, audit_checked_study
from .workflow.json_input import JSONLimitExceeded


def register(commands):
    from . import cli_refinement
    sub = commands.add_parser('checked-study', help='search using checked representative scores').add_subparsers(
        dest='checked_verb', required=True)
    cli_refinement.register(sub)
    run = sub.add_parser('run', help='run or resume to a total number of proposals')
    summary = sub.add_parser('summary', help='read one snapshot of the historical frontier')
    one = sub.add_parser('trial', help='read one bound proposal and its representative evidence')
    audit = sub.add_parser('audit', help='replay the trajectory and independently inspect its scores')
    for parser in (run, summary, one, audit):
        parser.add_argument('database')
    run.add_argument('--lift', type=int, required=True)
    run.add_argument('--terms', type=int, required=True)
    run.add_argument('--trials', type=int, required=True)
    run.add_argument('--strategy', choices=('random', 'mutate'), default='random')
    run.add_argument('--identity', choices=('affine', 'description'), default='affine')
    run.add_argument('--seed', type=int, default=0)
    run.add_argument('--restart-interval', type=int, default=10)
    add_assessment_arguments(run)
    for name in ('max-total-exclusion-steps', 'max-storage-bytes', 'max-score-bytes', 'max-frontier'):
        run.add_argument('--' + name, type=int)
    for parser in (run, audit):
        for name in ('max-trials', 'max-evaluations', 'max-affine-steps', 'max-lift-comparison-units', 'max-proposal-sites'):
            parser.add_argument('--' + name, type=int)
    summary.add_argument('--max-frontier', type=int, default=100)
    one.add_argument('--trial', type=int, required=True)
    one.add_argument('--max-input-bytes', type=int, default=10_000_000)
    audit.add_argument('--max-input-bytes', type=int)
    audit.add_argument('--max-reader-exclusion-steps', type=int)
    audit.add_argument('--max-axis', type=int)
    audit.add_argument('--max-matrix-bits', type=int)


def _options(args, names):
    return {name: getattr(args, name) for name in names if getattr(args, name) is not None}


def run(args):
    try:
        verb = args.checked_verb
        if verb in ('run', 'audit'):
            common = _options(args, ('max_trials', 'max_evaluations', 'max_proposal_sites', 'max_lift_comparison_units'))
            affine = AffineLimits() if args.max_affine_steps is None else AffineLimits(max_steps=args.max_affine_steps)
        if verb in ('decide', 'inspect-decision'):
            from . import cli_refinement
            result, ok = cli_refinement.run(args)
        elif verb == 'run':
            storage = _options(args, ('max_total_exclusion_steps', 'max_storage_bytes', 'max_score_bytes', 'max_frontier'))
            config = CheckedStudyConfig(args.lift, args.terms, seed=args.seed, restart_interval=args.restart_interval,
                                        identity=args.identity, strategy=args.strategy, affine=affine,
                                        assessment=AssessmentLimits(**assessment_options(args)), **common, **storage)
            result = run_checked_study(args.database, config, target_trials=args.trials)
            ok = result['stop_reason'] == 'target_reached'
        elif verb == 'trial':
            result = read_checked_trial(args.database, args.trial, max_bytes=args.max_input_bytes)
            ok = True
        elif verb == 'summary':
            result = read_checked_study(args.database, max_frontier=args.max_frontier)
            ok = True
        else:
            policy = AssessmentLimits(**_options(args, ('max_axis', 'max_matrix_bits')))
            if args.max_reader_exclusion_steps is not None:
                inspection = replace(policy.inspection, max_exclusion_verify_steps=args.max_reader_exclusion_steps)
                policy = replace(policy, inspection=inspection)
            limits = StudyReplayLimits(affine=affine, assessment=policy, **common, **_options(args, ('max_input_bytes',)))
            result = audit_checked_study(args.database, limits=limits)
            ok = result['status'] == 'checked'
    except JSONLimitExceeded as error:
        result, ok = {'status': 'budget_exhausted', 'reason': str(error)}, False
    except KeyError as error:
        result, ok = {'status': 'not_found', 'reason': str(error)}, False
    except (ValueError, TypeError, OSError, sqlite3.Error) as error:
        result, ok = {'status': 'invalid_request', 'reason': str(error)}, False
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 0 if ok else 2
