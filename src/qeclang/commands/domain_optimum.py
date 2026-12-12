"""Search a cyclic divisor domain and inspect mathematical distance bounds."""
from dataclasses import replace
from pathlib import Path

from qeclang.workflow.json_input import load_json
from .cyclic_portfolio import (
    add_production_options, add_verification_options, production_limits, reader_limits,
)


VERBS = ("optimize", "combine", "inspect-optimum")
_SHARED = {
    "max_order": "maximum cyclic order",
    "max_terms": "maximum terms per seed",
    "max_half_tuples": "maximum combined half tuples per weight",
    "max_domain_steps": "domain indexing or independent counting allowance",
    "max_chart_steps": "quotient work allowance for domain membership",
    "max_bound_steps": "arithmetic work allowance for the domain upper bound",
    "max_input_bytes": "maximum bytes per JSON input",
}
_SEARCH = {
    "index": "assess only this zero-based pair index",
    "seed": "seed for sampling indices without replacement",
    "max_trials": "maximum number of member assessments",
    "max_total_steps": "total production work allowance across assessments",
    "max_bound_candidates": "additional Gray-code words for the domain upper bound",
}


def register(verbs):
    search = verbs.add_parser("optimize", help="seek the greatest distance among members with k > 0",
                              description="Assess a single index or sample uniformly without replacement.")
    combine = verbs.add_parser("combine", help="compose a member, domain bound and portfolio without search")
    inspect = verbs.add_parser("inspect-optimum", help="verify bounds on the maximum domain distance",
                               description="Verify the mathematical bounds or optimum only. "
                                           "The proposal sequence and search history remain unverified.")
    for parser in (search, combine, inspect):
        parser.add_argument("spec", type=Path, help="qeclang.cyclic_divisor_spec.v1 domain specification")
        for name, description in _SHARED.items():
            parser.add_argument("--" + name.replace("_", "-"), help=description)
        add_verification_options(parser)
    for name, description in _SEARCH.items():
        search.add_argument("--" + name.replace("_", "-"), help=description)
    add_production_options(search, study=True)
    search.add_argument("--format", choices=("search", "proof"), default="search",
                         help="emit the full search result or just its retained proof")
    combine.add_argument("choice", type=Path, help="indexed member receipt")
    combine.add_argument("bound", type=Path, help="domain upper-bound receipt")
    combine.add_argument("portfolio", type=Path, help="cyclic portfolio receipt for the same member")
    inspect.add_argument("file", type=Path, help="complete search result or bare mathematical proof")


def _domain_options(values):
    common = {key: values[key] for key in ("max_order", "max_terms") if key in values}
    domain = {**common, **{key: values[key] for key in ("max_half_tuples", "max_chart_steps") if key in values}}
    bound = common.copy()
    if "max_domain_steps" in values:
        domain["max_steps"] = values["max_domain_steps"]
    if "max_bound_steps" in values:
        bound["max_steps"] = values["max_bound_steps"]
    return domain, bound


def run(args, integer):
    from qeclang.constructions.cyclic_domain import CyclicDivisorSpec
    from qeclang.experiments.domain_optimum import (
        SEARCH_SCHEMA, DomainSearchLimits, OptimumReaderLimits, certify_domain_optimum, check_domain_optimum,
        check_domain_search, optimize_cyclic_domain,
    )
    options = {key: integer(getattr(args, key)) for key in (_SHARED | _SEARCH)
               if getattr(args, key, None) is not None}
    domain, bound = _domain_options(options)
    search = args.domain_verb == "optimize"
    base = DomainSearchLimits() if search else None
    reader = base.reader if search else OptimumReaderLimits()
    wire = replace(reader.wire, max_bytes=options.get("max_input_bytes", reader.wire.max_bytes))
    spec = CyclicDivisorSpec.from_dict(load_json(args.spec, limits=wire))
    inspection, program = reader_limits(args, reader.inspection, reader.program)
    reader = replace(reader, inspection=inspection, program=program, wire=wire,
                     domain=replace(reader.domain, **domain), bound=replace(reader.bound, **bound))
    if args.domain_verb == "combine":
        inputs = (load_json(path, limits=wire) for path in (args.choice, args.bound, args.portfolio))
        result = certify_domain_optimum(spec, *inputs, limits=reader)
        return result, result["status"] == "optimal"
    if not search:
        item = load_json(args.file, limits=wire)
        verify = (check_domain_search if type(item) is dict and item.get("schema") == SEARCH_SCHEMA
                  else check_domain_optimum)
        result = verify(spec, item, limits=reader)
        return result, result["status"] == "checked"

    if "max_bound_candidates" in options:
        bound["max_candidates"] = options["max_bound_candidates"]
    portfolio = production_limits(args)
    if args.max_steps is None:
        portfolio = replace(portfolio, max_steps=base.portfolio.max_steps)
    limits = replace(base, reader=reader, portfolio=portfolio,
                     domain=replace(base.domain, **domain), bound=replace(base.bound, **bound),
                     **{key: options[key] for key in ("seed", "max_trials", "max_total_steps") if key in options})
    result = optimize_cyclic_domain(spec, index=options.get("index"), limits=limits)
    if args.format == "proof":
        return (result["proof"], True) if result["proof"] is not None else (result, False)
    return result, result["status"] in ("optimal", "empty")
