"""Certify affine coverage of a cyclic domain and assess representative distances."""
from dataclasses import replace
from pathlib import Path

from qeclang.workflow.json_input import load_json
from .cyclic_portfolio import (
    add_production_options, add_verification_options, production_limits, reader_limits,
)
from .domain_optimum import _domain_options


VERBS = ("cover", "inspect-cover", "evaluate-cover", "inspect-coverage")
_COMMON = {
    "max_order": "maximum cyclic order",
    "max_terms": "maximum terms per seed",
    "max_half_tuples": "maximum combined half tuples per weight",
    "max_domain_steps": "domain indexing or counting allowance",
    "max_members": "maximum number of mapped domain members",
    "max_groups": "maximum number of affine representatives",
    "max_rank_steps": "work allowance for independent verification of member indices",
    "max_affine_steps": "work allowance for affine actions",
    "max_affine_bits": "workspace bit allowance for affine actions",
    "max_affine_order": "maximum cyclic order for affine actions",
    "max_affine_terms": "combined term allowance for affine actions",
    "max_input_bytes": "maximum bytes per JSON input",
}
_DISTANCE = {
    "max_evaluations": "maximum number of representative evaluations",
    "max_bound_steps": "arithmetic work allowance for the domain upper bound",
}
_PRODUCTION = {
    "max_total_steps": "total production work across representatives",
    "max_bound_candidates": "additional Gray-code words for the domain upper bound",
}


def register(verbs):
    cover = verbs.add_parser("cover", help="cover a cyclic domain by affine representatives")
    inspect = verbs.add_parser("inspect-cover", help="verify the actions linking members to representatives")
    evaluate = verbs.add_parser("evaluate-cover", help="assess the distances of affine representatives")
    check = verbs.add_parser("inspect-coverage", help="verify distance counts and bounds across the domain")
    for parser in (cover, inspect, evaluate, check):
        parser.add_argument("spec", type=Path, help="qeclang.cyclic_divisor_spec.v1 domain specification")
        for name, description in _COMMON.items():
            parser.add_argument("--" + name.replace("_", "-"), help=description)
    for parser in (evaluate, check):
        for name, description in _DISTANCE.items():
            parser.add_argument("--" + name.replace("_", "-"), help=description)
        add_verification_options(parser)
    add_production_options(evaluate, study=True)
    inspect.add_argument("cover", type=Path, help="saved affine cover")
    evaluate.add_argument("--cover", type=Path, help="reuse a saved cover after checking its actions")
    for name, description in _PRODUCTION.items():
        evaluate.add_argument("--" + name.replace("_", "-"), help=description)
    check.add_argument("receipt", type=Path, help="saved result from evaluate-cover")


def _cover_limits(base, domain, options):
    affine = {"max_" + key.removeprefix("max_affine_"): value for key, value in options.items()
              if key.startswith("max_affine_")}
    return replace(base, domain=replace(base.domain, **domain), affine=replace(base.affine, **affine),
                   **{k: options[k] for k in ("max_members", "max_groups", "max_rank_steps") if k in options})


def run(args, integer):
    from qeclang.constructions.cyclic_cover import check_cyclic_cover, cover_cyclic_domain
    from qeclang.constructions.cyclic_domain import CyclicDivisorSpec
    from qeclang.experiments.domain_coverage import (
        CoverageLimits, CoverageReaderLimits, check_domain_coverage, evaluate_domain_coverage,
    )
    options = {k: integer(getattr(args, k)) for k in (_COMMON | _DISTANCE | _PRODUCTION)
               if getattr(args, k, None) is not None}
    domain, bound = _domain_options(options)
    verb = args.domain_verb
    base = CoverageLimits() if verb == "evaluate-cover" else None
    reader = base.reader if base is not None else CoverageReaderLimits()
    wire = replace(reader.wire, max_bytes=options.get("max_input_bytes", reader.wire.max_bytes))
    spec = CyclicDivisorSpec.from_dict(load_json(args.spec, limits=wire))
    cover = _cover_limits(reader.cover, domain, options)
    if verb == "cover":
        result = cover_cyclic_domain(spec, limits=cover)
        return result, result["status"] == "complete"
    if verb == "inspect-cover":
        result = check_cyclic_cover(spec, load_json(args.cover, limits=wire), limits=cover)
        return result, result["status"] == "checked"

    inspection, program = reader_limits(args, reader.inspection, reader.program)
    reader = replace(reader, inspection=inspection, program=program, wire=wire,
                     cover=cover, bound=replace(reader.bound, **bound),
                     max_evaluations=options.get("max_evaluations", reader.max_evaluations))
    if verb == "inspect-coverage":
        result = check_domain_coverage(spec, load_json(args.receipt, limits=wire), limits=reader)
        return result, result["status"] == "checked"

    portfolio = production_limits(args)
    if args.max_steps is None:
        portfolio = replace(portfolio, max_steps=base.portfolio.max_steps)
    if "max_bound_candidates" in options:
        bound["max_candidates"] = options["max_bound_candidates"]
    limits = replace(base, reader=reader, portfolio=portfolio, bound=replace(base.bound, **bound),
                     cover=_cover_limits(base.cover, domain, options),
                     max_evaluations=options.get("max_evaluations", base.max_evaluations),
                     max_total_steps=options.get("max_total_steps", base.max_total_steps))
    saved = load_json(args.cover, limits=wire) if args.cover is not None else None
    if args.cover is not None and saved is None:
        raise ValueError("expected a saved cyclic cover")
    result = evaluate_domain_coverage(spec, cover=saved, limits=limits)
    return result, result["status"] in ("optimal", "empty", "no_logicals")
