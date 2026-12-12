"""Run or independently inspect a scalar cyclic distance portfolio."""
from dataclasses import replace
import json
from pathlib import Path

from qeclang.algebra.polynomial import WorkLimitExceeded
from qeclang.cli_structured import construction_input
from qeclang.workflow import ProgramLimits
from qeclang.workflow.json_input import JSONLimitExceeded, JSONLimits, load_json
from .workflow_limits import add_cyclic_options, add_symbolic_options, cyclic_options, symbolic_options


_SEARCH = {
    "max_steps": "total production work allowance",
    "max_orbit_work": "work allowance for quotient orbit analysis",
    "max_span": "largest admitted trellis span (0 to 16)",
    "max_layer_steps": "work allowance for symbolic low-weight checks",
    "max_probes": "maximum logical probes (0 to 8)",
}
_PHYSICAL = {
    "max_indices": "physical search and branch proof index limit",
    "max_through": "largest physical exclusion weight",
    "regions": "number of sampled physical regions",
    "max_region_candidates": "maximum candidates per region",
    "max_region_steps": "total work allowance across all regions",
}
_MATRICES = ("max_axis", "max_matrix_bits")
_VERIFY = ("max_lift_degree", "max_lift_comparison_units", "max_symbolic_terms",
           "max_exclusion_verify_steps", "max_exclusion_indices")


def add_verification_options(parser, *, study_audit=False):
    for name in (*_MATRICES, *_VERIFY, "max_artifact_bytes"):
        flags = ["--" + name.replace("_", "-")]
        if study_audit and name == "max_exclusion_verify_steps":
            flags.append("--max-reader-exclusion-steps")
        parser.add_argument(*flags, type=int)
    add_cyclic_options(parser)
    add_symbolic_options(parser)


def add_production_options(parser, *, study=False):
    for key, description in (_SEARCH | _PHYSICAL).items():
        if study and key == "max_steps":
            description = "production work per fresh representative evaluation"
        parser.add_argument("--" + key.replace("_", "-"), type=int, help=description)
    parser.add_argument("--region-seed" if study else "--seed", dest="region_seed",
                        type=int, help="random seed for physical region sampling")


def register(commands):
    root = commands.add_parser("cyclic-portfolio", help="combine symbolic and physical cyclic distance proofs")
    verbs = root.add_subparsers(dest="portfolio_verb", required=True)
    produce = verbs.add_parser("run", help="search a scalar cyclic construction and emit checked evidence")
    inspect = verbs.add_parser("inspect", help="verify a saved portfolio receipt under fresh limits")
    for parser in (produce, inspect):
        parser.add_argument("source", type=Path, help="scalar cyclic construction manifest")
        parser.add_argument("--max-input-bytes", type=int, default=32_000_000, help="maximum bytes per JSON input")
        add_verification_options(parser)
    produce.add_argument("--format", choices=("receipt", "program", "run"), default="receipt",
                         help="emit the portfolio receipt or just its proof program or run")
    add_production_options(produce)
    inspect.add_argument("receipt", type=Path, help="complete portfolio receipt from cyclic-portfolio run")


def _options(args, names):
    return {name: getattr(args, name) for name in names if getattr(args, name) is not None}


def reader_limits(args, inspection, program):
    """Keep caller-selected cumulative budgets when an option is omitted."""
    symbolic, imported = symbolic_options(args)
    if args.max_artifact_bytes is not None:
        imported["max_bytes"] = args.max_artifact_bytes
    if args.max_exclusion_indices is not None:
        imported["max_low_weight_indices"] = args.max_exclusion_indices
    artifacts = replace(inspection.artifacts, **imported, **_options(args, _MATRICES))
    policy = replace(inspection, artifacts=artifacts, **_options(args, _VERIFY), **cyclic_options(args))
    return policy, replace(program, **symbolic)


def production_limits(args):
    from qeclang.experiments.cyclic_portfolio import CyclicPortfolioLimits
    base = CyclicPortfolioLimits()
    symbolic, _ = symbolic_options(args)
    matrices = _options(args, _MATRICES)
    physical = _options(args, _PHYSICAL)
    if args.region_seed is not None:
        physical["seed"] = args.region_seed
    verification = {**_options(args, _VERIFY), **cyclic_options(args)}
    if args.max_matrix_bits is not None:
        verification["max_exclusion_bits"] = args.max_matrix_bits
    execution = replace(base.execution, **verification, **matrices, **_options(args, ("max_artifact_bytes",)))
    return replace(base, physical=replace(base.physical, **physical, **matrices), execution=execution,
                   program=replace(base.program, **symbolic), **_options(args, _SEARCH))


def _action(args, lift, wire):
    from qeclang.experiments.cyclic_portfolio import (
        DEFAULT_INSPECTION, certify_cyclic_portfolio, check_cyclic_portfolio,
    )
    if args.portfolio_verb == "inspect":
        limits, program = reader_limits(args, replace(DEFAULT_INSPECTION, record=wire), ProgramLimits())
        result = check_cyclic_portfolio(lift, load_json(args.receipt, limits=wire),
                                        limits=limits, program_limits=program)
        return result, result["status"] == "checked"

    result = certify_cyclic_portfolio(lift, limits=production_limits(args))
    if (args.format != "receipt" and result["status"] in ("exact", "bounded", "no_logicals")
            and result.get(args.format) is not None):
        return result[args.format], True
    return result, result["status"] in ("exact", "no_logicals")


def run(args):
    try:
        wire = JSONLimits(max_bytes=args.max_input_bytes, max_payload_depth=96,
                          max_payload_items=8_000_000, max_integer_bits=4096)
        lift = construction_input(load_json(args.source, limits=wire), wire)
        result, ok = _action(args, lift, wire)
    except (JSONLimitExceeded, WorkLimitExceeded) as exc:
        result, ok = {"status": "budget_exhausted", "reason": str(exc)}, False
    except (ValueError, TypeError, KeyError, OSError, OverflowError, RecursionError) as exc:
        result, ok = {"status": "invalid_request", "reason": str(exc)}, False
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 0 if ok else 2
