"""Index fixed-weight cyclic constructions and bound distance from a shared divisor."""
import json
from pathlib import Path
from random import Random

from qeclang.algebra.polynomial import WorkLimitExceeded
from qeclang.constructions import records
from qeclang.workflow.json_input import JSONLimitExceeded, JSONLimits, load_json, loads_json
from . import domain_coverage, domain_optimum


_LIMITS = {
    "max_order": "maximum cyclic order",
    "max_terms": "maximum terms per seed",
    "max_half_tuples": "maximum combined half tuples per weight",
    "max_steps": "domain preparation or independent counting allowance",
    "max_chart_steps": "polynomial quotient allowance",
}
_BOUND_LIMITS = ("max_order", "max_terms", "max_steps")


def register(commands):
    root = commands.add_parser("cyclic-domain", help="index and bound cyclic seed pairs with a prescribed divisor")
    verbs = root.add_subparsers(dest="domain_verb", required=True)
    count = verbs.add_parser("count", help="count admissible ordered pairs of supports")
    select = verbs.add_parser("select", help="certify a pair by its zero-based index")
    rank = verbs.add_parser("rank", help="recover and certify a construction's index")
    check = verbs.add_parser("check", help="independently verify a population count or indexed construction")
    sample = verbs.add_parser("sample", help="draw a uniform index and certify the selected pair")
    scope = ("The upper bound applies to every member with k > 0. "
             "Existence of such a member is a separate question.")
    bound = verbs.add_parser("bound", help="bound distance for all members with k > 0", description=scope)
    inspect = verbs.add_parser("inspect-bound", help="verify a conditional domain upper bound", description=scope)
    witness = verbs.add_parser("witness", help="realize the bound on a specific domain member")
    for parser in (count, select, rank, check, sample, bound, inspect, witness):
        parser.add_argument("spec", type=Path, help="qeclang.cyclic_divisor_spec.v1 domain specification")
        parser.add_argument("--max-input-bytes", default="8000000", help="maximum bytes per JSON input")
    for parser in (count, select, rank, check, sample):
        for name, description in _LIMITS.items():
            parser.add_argument("--" + name.replace("_", "-"), help=description)
    for parser in (bound, inspect, witness):
        parser.add_argument("--max-order", help="maximum cyclic order")
        parser.add_argument("--max-terms", help=("maximum combined seed support size" if parser is witness
                                                else "maximum terms per seed"))
        parser.add_argument("--max-steps", help="arithmetic work allowance")
    for parser in (bound, inspect):
        parser.add_argument("--target", metavar="D", help="test whether the bound rules out distance at least D")
    for parser in (inspect, witness):
        parser.add_argument("bound", type=Path, help="receipt from cyclic-domain bound")
    bound.add_argument("--max-candidates", help="additional Gray-code words to examine after the initial word")
    witness.add_argument("source", type=Path, help="qeclang.construction.v1 domain member")
    witness.add_argument("chart", type=Path, help="bare quotient certificate or successful certify receipt")
    witness.add_argument("--max-output-sites", help="total operator and dual support limit")
    for parser in (select, rank, sample):
        parser.add_argument("--format", choices=("receipt", "construction"), default="receipt",
                            help="emit a checkable receipt or its construction manifest")
    select.add_argument("index", help="zero-based decimal index")
    rank.add_argument("source", type=Path, help="qeclang.construction.v1 manifest")
    check.add_argument("receipt", type=Path, help="receipt from count, select, rank or sample")
    sample.add_argument("--seed", required=True, metavar="INT", help="integer seed for index sampling")
    domain_optimum.register(verbs)
    domain_coverage.register(verbs)


def _integer(text):
    """Bound numeric arguments before conversion and reject floats and booleans."""
    value = loads_json(text, limits=JSONLimits(max_bytes=2048, max_integer_bits=4096))
    if type(value) is not int:
        raise ValueError("expected a decimal integer")
    return value


def _source_input(data, spec, wire):
    """Limit construction to the scalar shapes and support size of the admitted domain."""
    policy = records.ConstructionLimits(
        max_bytes=wire.max_bytes, max_factors=1, max_rows=1, max_columns=1, max_entries=2,
        max_order=spec.order, max_group_size=spec.order, max_sites=2*spec.order,
        max_terms=spec.weight_a + spec.weight_b, max_exponent=spec.order - 1,
    )
    return records.from_dict(data, limits=policy)


def _options(args, keys):
    return {name: _integer(getattr(args, name)) for name in keys if getattr(args, name, None) is not None}


def _bound_action(args, spec, wire):
    from qeclang.analysis.divisor_bound import (
        DivisorBoundLimits, certify_divisor_bound, check_divisor_bound, materialize_divisor_bound,
    )
    if args.domain_verb == "witness":
        from qeclang.analysis.cyclic_quotient import CyclicQuotientLimits
        from qeclang.cli_cyclic_quotient import _chart
        limits = CyclicQuotientLimits(**_options(args, (*_BOUND_LIMITS, "max_output_sites")))
        if spec.order > limits.max_order or spec.weight_a + spec.weight_b > limits.max_terms:
            raise WorkLimitExceeded("domain member exceeds quotient order or term limit")
        receipt = load_json(args.bound, limits=wire)
        lift = _source_input(load_json(args.source, limits=wire), spec, wire)
        data = load_json(args.chart, limits=wire)
        try:
            chart = _chart(data)
        except ValueError as exc:
            return {"status": "invalid_record", "reason": str(exc)}, False
        result = materialize_divisor_bound(spec, receipt, lift, chart, limits=limits)
        return result, result["status"] == "logical"

    limits = DivisorBoundLimits(**_options(args, (*_BOUND_LIMITS, "max_candidates")))
    target = None if args.target is None else _integer(args.target)
    if args.domain_verb == "bound":
        result = certify_divisor_bound(spec, target=target, limits=limits)
        return result, result["status"] == "bounded"
    result = check_divisor_bound(spec, load_json(args.bound, limits=wire), target=target, limits=limits)
    return result, result["status"] == "checked"


def _action(args):
    if args.domain_verb in domain_optimum.VERBS:
        return domain_optimum.run(args, _integer)
    if args.domain_verb in domain_coverage.VERBS:
        return domain_coverage.run(args, _integer)
    from qeclang.constructions.cyclic_domain import (
        CyclicDivisorSpec, DivisorLimits, build_cyclic_domain, certify_cyclic_choice, check_cyclic_choice,
    )
    size = _integer(args.max_input_bytes)
    wire = JSONLimits(max_bytes=size, max_integer_bits=4096, max_string_length=size)
    spec = CyclicDivisorSpec.from_dict(load_json(args.spec, limits=wire))
    verb = args.domain_verb
    if verb in ("bound", "inspect-bound", "witness"):
        return _bound_action(args, spec, wire)
    limits = DivisorLimits(**_options(args, _LIMITS))
    if verb == "check":
        from qeclang.constructions.cyclic_domain import check_cyclic_count
        from qeclang.constructions.cyclic_domain.model import COUNT
        row = load_json(args.receipt, limits=wire)
        check = check_cyclic_count if type(row) is dict and row.get("schema") == COUNT else check_cyclic_choice
        result = check(spec, row, limits=limits)
        return result, result["status"] == "checked"

    domain = build_cyclic_domain(spec, limits=limits)
    if verb == "count":
        return domain.summary(), True
    if verb == "sample":
        seed = _integer(args.seed)
        if not domain.size:
            return {**domain.summary(), "status": "no_candidates", "reason": "empty cyclic domain"}, False
        index = Random(seed).randrange(domain.size)
    elif verb == "rank":
        lift = _source_input(load_json(args.source, limits=wire), spec, wire)
        index = domain.rank(lift)
    else:
        index = _integer(args.index)
    result = certify_cyclic_choice(domain, index)
    ok = result["status"] == "certified"
    return (result["construction"] if ok and args.format == "construction" else result), ok


def run(args):
    try:
        result, ok = _action(args)
    except (JSONLimitExceeded, WorkLimitExceeded) as exc:
        result, ok = {"status": "budget_exhausted", "reason": str(exc)}, False
    except (ValueError, TypeError, KeyError, IndexError, OSError, OverflowError, RecursionError) as exc:
        result, ok = {"status": "invalid_request", "reason": str(exc)}, False
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 0 if ok else 2
