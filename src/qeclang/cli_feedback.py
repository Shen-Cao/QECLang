"""Command-line interface for checked tie-breaking in live cyclic mutation studies."""
from dataclasses import replace
import json
import sqlite3

from .cli_study import add_assessment_arguments, assessment_options
from .constructions.cyclic_affine import AffineLimits
from .experiments.assessment import AssessmentLimits
from .experiments.checked_study import CheckedStudyConfig
from .workflow.json_input import JSONLimitExceeded


def register(commands):
    command = commands.add_parser("feedback-study", help="use checked distance comparisons during mutation")
    sub = command.add_subparsers(dest="feedback_verb", required=True)
    run = sub.add_parser("run", help="run or resume to the requested total trial count")
    audit = sub.add_parser("audit", help="replay the full trajectory and verify its parent decisions")
    trial = sub.add_parser("trial", help="read one proposal, its parent decision and retained evidence")
    summary = sub.add_parser("summary", help="read the current parent and work totals")
    for parser in (run, audit, trial, summary):
        parser.add_argument("database")
    run.add_argument("--lift", type=int, required=True)
    run.add_argument("--terms", type=int, required=True)
    run.add_argument("--trials", type=int, required=True)
    run.add_argument("--seed", type=int, default=0)
    run.add_argument("--restart-interval", type=int, default=10)
    run.add_argument("--identity", choices=("description", "affine"), default="affine")
    run.add_argument("--mode", choices=("earliest", "refine_ties"), default="refine_ties")
    add_assessment_arguments(run)
    run.add_argument("--pair-method", choices=("syndrome_branch", "syndrome_classes"))
    run.add_argument("--pair-depth", type=int, help="maximum exclusion weight requested during a comparison")
    run.add_argument("--pair-steps", type=int, help="additional exclusion-production ceiling per comparison")
    run.add_argument("--pair-calls", type=int, help="maximum number of representative refinements per comparison")
    for name in ("max-total-exclusion-steps", "max-score-bytes", "max-storage-bytes",
                 "max-receipt-bytes", "max-total-receipt-bytes"):
        run.add_argument("--" + name, type=int)
    for parser in (run, audit):
        for name in ("max-trials", "max-evaluations", "max-comparisons", "max-affine-steps",
                     "max-proposal-sites", "max-lift-comparison-units"):
            parser.add_argument("--" + name, type=int)
    for parser in (trial, audit):
        parser.add_argument("--max-input-bytes", type=int)
    trial.add_argument("--trial", type=int, required=True)
    audit.add_argument("--max-reader-exclusion-steps", type=int)
    audit.add_argument("--max-refinement-calls", type=int)
    summary.add_argument("--max-frontier", type=int, default=100)


def _supplied(args, *names):
    return {name: getattr(args, name) for name in names if getattr(args, name) is not None}


def _policies(args):
    from .experiments.feedback_study import FeedbackPolicy
    from .experiments.refinement_decision import ContenderLimits
    common = _supplied(args, "max_trials", "max_evaluations", "max_proposal_sites", "max_lift_comparison_units")
    budget = _supplied(args, "max_total_exclusion_steps", "max_storage_bytes", "max_score_bytes")
    affine = AffineLimits() if args.max_affine_steps is None else AffineLimits(max_steps=args.max_affine_steps)
    config = CheckedStudyConfig(args.lift, args.terms, seed=args.seed, strategy="mutate", identity=args.identity,
                                restart_interval=args.restart_interval, affine=affine,
                                assessment=AssessmentLimits(**assessment_options(args)), **common, **budget)
    pair = ContenderLimits()
    assessment = {}
    if args.pair_depth is not None:
        assessment["exclusion_through"] = args.pair_depth
    if args.pair_method is not None:
        assessment["exclusion_method"] = args.pair_method
    pair = replace(pair, assessment=replace(pair.assessment, **assessment),
                   max_calls=pair.max_calls if args.pair_calls is None else args.pair_calls,
                   max_exclusion_steps=pair.max_exclusion_steps if args.pair_steps is None else args.pair_steps)
    return config, FeedbackPolicy(mode=args.mode, contender=pair, **_supplied(args, "max_comparisons",
                                  "max_receipt_bytes", "max_total_receipt_bytes"))


def _audit(args):
    from .experiments.feedback_audit import FeedbackReplayLimits, audit_feedback_study
    limits = FeedbackReplayLimits()
    assessment = limits.assessment
    if args.max_reader_exclusion_steps is not None:
        assessment = replace(assessment, inspection=replace(assessment.inspection,
                             max_exclusion_verify_steps=args.max_reader_exclusion_steps))
    affine = limits.affine if args.max_affine_steps is None else replace(limits.affine, max_steps=args.max_affine_steps)
    return audit_feedback_study(args.database, limits=replace(limits, assessment=assessment, affine=affine,
                                **_supplied(args, "max_trials", "max_evaluations", "max_comparisons", "max_input_bytes",
                                            "max_proposal_sites", "max_lift_comparison_units", "max_refinement_calls")))


def run(args):
    from .experiments.feedback_study import read_feedback_event, read_feedback_study, run_feedback_study
    try:
        if args.feedback_verb == "run":
            config, policy = _policies(args)
            result = run_feedback_study(args.database, config, policy=policy, target_trials=args.trials)
            ok = result["stop_reason"] == "target_reached"
        elif args.feedback_verb == "audit":
            result = _audit(args)
            ok = result["status"] == "checked"
        elif args.feedback_verb == "summary":
            result = read_feedback_study(args.database, max_frontier=args.max_frontier)
            ok = True
        else:
            options = {} if args.max_input_bytes is None else {"max_bytes": args.max_input_bytes}
            result, ok = read_feedback_event(args.database, args.trial, **options), True
    except JSONLimitExceeded as error:
        result, ok = {"status": "budget_exhausted", "reason": str(error)}, False
    except KeyError as error:
        result, ok = {"status": "not_found", "reason": str(error)}, False
    except (OSError, sqlite3.Error, TypeError, ValueError) as error:
        result, ok = {"status": "invalid_request", "reason": str(error)}, False
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 0 if ok else 2
