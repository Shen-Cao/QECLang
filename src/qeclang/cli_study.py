"""CLI entry points for atomic, resumable construction search studies."""
from dataclasses import asdict

from qeclang.experiments.study import StudyConfig, read_study, run_study
from qeclang.cli_structured import add_analysis_arguments, analysis_options

_AUDIT_LIMITS = ('max_axis', 'max_matrix_bits', 'max_rank_bits', 'max_rank_rows', 'max_basis_bits',
                 'max_exclusion_steps', 'max_exclusion_bits', 'max_exclusion_indices', 'exclusion_through')


def add_assessment_arguments(parser):
    for name in _AUDIT_LIMITS:
        parser.add_argument('--' + name.replace('_', '-'), type=int)
    parser.add_argument('--exclusion-method', choices=('syndrome_classes', 'syndrome_branch'))


def assessment_options(args):
    return {name: getattr(args, name) for name in (*_AUDIT_LIMITS, 'exclusion_method') if getattr(args, name) is not None}


def register(commands):
    command = commands.add_parser("study", help="resume a bounded structured search to a total trial count")
    command.add_argument("database")
    command.add_argument("--trials", type=int, default=10)
    command.add_argument("--lift", type=int, default=7)
    command.add_argument("--terms", type=int, default=3)
    command.add_argument("--seed", type=int, default=0)
    command.add_argument("--strategy", choices=("random", "mutate"), default="random")
    command.add_argument("--restart-interval", type=int, default=10)
    add_analysis_arguments(command, max_bits=10_000_000)
    command.add_argument("--max-weight", type=int, default=2)
    command.add_argument("--max-candidates", type=int, default=100_000)
    command.add_argument("--max-distance-n", type=int, default=128)
    inspect = commands.add_parser("study-results", help="read completed study results without mutation")
    inspect.add_argument("database")
    audit = commands.add_parser("study-audit", help="independently check a saved scalar cyclic trial")
    audit.add_argument("database")
    audit.add_argument("--trial", required=True, type=int, help="zero-based trial index")
    audit.add_argument("--max-input-bytes", type=int, default=4_000_000)
    audit.add_argument("--max-lift-comparison-units", type=int, default=1_000_000)
    add_assessment_arguments(audit)


def run(args):
    if args.command == "study-results":
        return asdict(read_study(args.database))
    config = StudyConfig(lift=args.lift, terms=args.terms, seed=args.seed,
                         strategy=args.strategy, restart_interval=args.restart_interval,
                         **analysis_options(args), max_weight=args.max_weight,
                         max_candidates=args.max_candidates, max_distance_n=args.max_distance_n)
    return asdict(run_study(args.database, config, target_trials=args.trials))


def audit(args):
    import json
    import sqlite3
    from qeclang.experiments.assessment import AssessmentLimits
    from qeclang.experiments.study_audit import audit_trial
    from qeclang.experiments.study_trial import StudyTrialNotFound
    from qeclang.workflow.json_input import JSONLimitExceeded

    try:
        options = assessment_options(args)
        result = audit_trial(args.database, args.trial, limits=AssessmentLimits(**options),
                             max_input_bytes=args.max_input_bytes,
                             max_lift_comparison_units=args.max_lift_comparison_units)
    except JSONLimitExceeded as error:
        result = {'status': 'budget_exhausted', 'reason': str(error)}
    except StudyTrialNotFound as error:
        result = {'status': 'not_found', 'reason': str(error)}
    except (ValueError, TypeError, KeyError, OSError, sqlite3.Error) as error:
        result = {'status': 'invalid_request', 'reason': str(error)}
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 0 if result['status'] == 'consistent' else 2
