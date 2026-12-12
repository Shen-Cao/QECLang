"""Count and index fixed-weight cyclic constructions satisfying a divisor constraint."""
import json
from pathlib import Path
from random import Random

from qeclang.algebra.polynomial import WorkLimitExceeded
from qeclang.constructions import records
from qeclang.workflow.json_input import JSONLimitExceeded, JSONLimits, load_json, loads_json


_LIMITS = {
    "max_order": "maximum cyclic order",
    "max_terms": "maximum terms per seed",
    "max_half_tuples": "maximum combined half tuples per weight",
    "max_steps": "domain preparation or independent counting allowance",
    "max_chart_steps": "polynomial quotient allowance",
}


def register(commands):
    root = commands.add_parser("cyclic-domain", help="index cyclic seed pairs with a prescribed divisor")
    verbs = root.add_subparsers(dest="domain_verb", required=True)
    count = verbs.add_parser("count", help="count admissible ordered pairs of supports")
    select = verbs.add_parser("select", help="certify a pair by its zero-based index")
    rank = verbs.add_parser("rank", help="recover and certify a construction's index")
    check = verbs.add_parser("check", help="independently verify a population count or indexed construction")
    sample = verbs.add_parser("sample", help="draw a uniform index and certify the selected pair")
    for parser in (count, select, rank, check, sample):
        parser.add_argument("spec", type=Path, help="qeclang.cyclic_divisor_spec.v1 domain specification")
        parser.add_argument("--max-input-bytes", default="8000000", help="maximum bytes per JSON input")
        for name, description in _LIMITS.items():
            parser.add_argument("--" + name.replace("_", "-"), help=description)
    for parser in (select, rank, sample):
        parser.add_argument("--format", choices=("receipt", "construction"), default="receipt",
                            help="emit a checkable receipt or its construction manifest")
    select.add_argument("index", help="zero-based decimal index")
    rank.add_argument("source", type=Path, help="qeclang.construction.v1 manifest")
    check.add_argument("receipt", type=Path, help="receipt from select, rank or sample")
    sample.add_argument("--seed", required=True, metavar="INT", help="integer seed for index sampling")


def _integer(text):
    """Bound numeric arguments before conversion and reject floats and booleans."""
    value = loads_json(text, limits=JSONLimits(max_bytes=2048, max_integer_bits=4096))
    if type(value) is not int:
        raise ValueError("expected a decimal integer")
    return value


def _rank_input(data, spec, wire):
    """Limit construction to the scalar shapes and support size of the admitted domain."""
    policy = records.ConstructionLimits(
        max_bytes=wire.max_bytes, max_factors=1, max_rows=1, max_columns=1, max_entries=2,
        max_order=spec.order, max_group_size=spec.order, max_sites=2*spec.order,
        max_terms=spec.weight_a + spec.weight_b, max_exponent=spec.order - 1,
    )
    return records.from_dict(data, limits=policy)


def _action(args):
    from qeclang.constructions.cyclic_domain import (
        CyclicDivisorSpec, DivisorLimits, build_cyclic_domain, certify_cyclic_choice, check_cyclic_choice,
    )
    limits = DivisorLimits(**{name: _integer(getattr(args, name)) for name in _LIMITS
                              if getattr(args, name) is not None})
    size = _integer(args.max_input_bytes)
    wire = JSONLimits(max_bytes=size, max_integer_bits=4096, max_string_length=size)
    spec = CyclicDivisorSpec.from_dict(load_json(args.spec, limits=wire))
    verb = args.domain_verb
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
        lift = _rank_input(load_json(args.source, limits=wire), spec, wire)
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
