"""Run and audit resumable scalar cyclic studies using portfolio evidence."""
from dataclasses import replace
import json
import sqlite3

from qeclang.algebra.polynomial import WorkLimitExceeded
from qeclang.constructions.cyclic_affine import AffineLimits
from qeclang.workflow.json_input import JSONLimitExceeded
from .cyclic_portfolio import (
    add_production_options, add_verification_options, production_limits, reader_limits,
)


_DOMAIN = ("max_trials", "max_evaluations", "max_proposal_sites")
_AFFINE = ("steps", "terms", "order", "bits")
_STORAGE = ("max_storage_bytes", "max_score_bytes", "max_frontier")


def register(commands):
    root = commands.add_parser("portfolio-study", help="select cyclic constructions using portfolio proofs")
    verbs = root.add_subparsers(dest="portfolio_study_verb", required=True)
    produce = verbs.add_parser("run", help="run or resume to a requested total number of trials")
    summary = verbs.add_parser("summary", help="read the historical frontier and work totals")
    trial = verbs.add_parser("trial", help="read one proposal and its representative evidence")
    audit = verbs.add_parser("audit", help="replay selection and independently check retained proofs")
    for parser in (produce, summary, trial, audit):
        parser.add_argument("database")
    for parser in (produce, audit):
        for name in _DOMAIN:
            parser.add_argument("--" + name.replace("_", "-"), type=int)
        for name in _AFFINE:
            parser.add_argument("--max-affine-" + name, type=int)
        add_verification_options(parser, study_audit=parser is audit)
    produce.add_argument("--lift", type=int, required=True)
    produce.add_argument("--terms", type=int, required=True)
    produce.add_argument("--trials", type=int, required=True, help="target trial count including saved trials")
    produce.add_argument("--strategy", choices=("random", "mutate"), default="random")
    produce.add_argument("--identity", choices=("description", "affine"), default="affine")
    produce.add_argument("--seed", type=int, default=0, help="seed for construction proposals")
    produce.add_argument("--restart-interval", type=int, default=10)
    produce.add_argument("--max-total-steps", type=int, help="cumulative production work for the entire study")
    for name in _STORAGE:
        produce.add_argument("--" + name.replace("_", "-"), type=int)
    add_production_options(produce, study=True)
    summary.add_argument("--max-frontier", type=int, default=100)
    trial.add_argument("--trial", type=int, required=True)
    for parser in (trial, audit):
        parser.add_argument("--max-input-bytes", type=int, help="maximum bytes to read from the study")


def _options(args, names):
    return {name: getattr(args, name) for name in names if getattr(args, name) is not None}


def _affine(args, base):
    fields = _options(args, ("max_affine_" + name for name in _AFFINE))
    return replace(base, **{key.replace("max_affine_", "max_"): value for key, value in fields.items()})


def _action(args):
    from qeclang.experiments.portfolio_study import (
        PortfolioReplayLimits, PortfolioStudyConfig, audit_portfolio_study, read_portfolio_study,
        read_portfolio_trial, run_portfolio_study,
    )
    verb = args.portfolio_study_verb
    if verb == "summary":
        return read_portfolio_study(args.database, max_frontier=args.max_frontier), True
    if verb == "trial":
        policy = {} if args.max_input_bytes is None else {"max_bytes": args.max_input_bytes}
        return read_portfolio_trial(args.database, args.trial, **policy), True
    if verb == "audit":
        base = PortfolioReplayLimits()
        inspection, program = reader_limits(args, base.inspection, base.program)
        limits = replace(base, inspection=inspection, program=program, affine=_affine(args, base.affine),
                         **_options(args, (*_DOMAIN, "max_input_bytes")))
        result = audit_portfolio_study(args.database, limits=limits)
        return result, result["status"] == "checked"
    config = PortfolioStudyConfig(
        lift=args.lift, terms=args.terms, seed=args.seed, strategy=args.strategy,
        identity=args.identity, restart_interval=args.restart_interval, affine=_affine(args, AffineLimits()),
        portfolio=production_limits(args), **_options(args, (*_DOMAIN, *_STORAGE, "max_total_steps")),
    )
    result = run_portfolio_study(args.database, config, target_trials=args.trials)
    return result, result["stop_reason"] == "target_reached"


def run(args):
    try:
        result, ok = _action(args)
    except (JSONLimitExceeded, WorkLimitExceeded) as exc:
        result, ok = {"status": "budget_exhausted", "reason": str(exc)}, False
    except KeyError as exc:
        result, ok = {"status": "not_found", "reason": str(exc)}, False
    except (ValueError, TypeError, OSError, sqlite3.Error, OverflowError, RecursionError) as exc:
        result, ok = {"status": "invalid_request", "reason": str(exc)}, False
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 0 if ok else 2
