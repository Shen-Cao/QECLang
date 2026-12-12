"""Profile minimum stabilizer supports and inspect local-unitary obstructions."""
import json
from pathlib import Path

from qeclang import io
from qeclang.algebra.polynomial import WorkLimitExceeded
from qeclang.cli_structured import construction_input
from qeclang.constructions import records
from qeclang.workflow.json_input import JSONLimitExceeded, JSONLimits, load_json, loads_json
from qeclang.workflow.lift_relations import check_lift, comparison_units


_LIMITS = {
    "max_axis": "maximum physical width or generator count per matrix",
    "max_matrix_bits": "maximum input and validation bits per code",
    "max_steps": "total algebra and profile processing allowance",
    "max_words": "total nonidentity stabilizer words visited",
    "max_supports": "maximum distinct minimum supports per profile",
    "max_pairs": "total support overlap calculations",
    "max_table_entries": "maximum half-space table size during inspection",
}
_SOURCE = "positive CSS, signed stabilizer or scalar cyclic construction JSON"


def register(commands):
    root = commands.add_parser("stabilizer-support", help="inspect minimum stabilizer supports and their overlaps")
    verbs = root.add_subparsers(dest="support_verb", required=True)
    scope = ("Distinct invariants rule out local-unitary equivalence even after qubit permutation. "
             "An unresolved result leaves equivalence open.")
    profile = verbs.add_parser("profile", help="compute a minimum stabilizer support profile")
    inspect = verbs.add_parser("inspect", help="verify a support profile against the original code")
    compare = verbs.add_parser("compare", help="test two codes for inequivalence", description=scope)
    review = verbs.add_parser("inspect-comparison", help="verify a comparison on both codes", description=scope)
    for parser in (profile, inspect):
        parser.add_argument("source", type=Path, help=_SOURCE)
    for parser in (compare, review):
        parser.add_argument("left", type=Path, help=_SOURCE)
        parser.add_argument("right", type=Path, help=_SOURCE)
    for parser in (inspect, review):
        parser.add_argument("receipt", type=Path, help="saved result to verify under fresh limits")
    for parser in (profile, inspect, compare, review):
        parser.add_argument("--max-input-bytes", default="8000000", help="maximum bytes per JSON input")
        parser.add_argument("--max-lift-comparison-units", default="1000000",
                            help="shared allowance to compare expanded rows with cyclic seed actions")
        for name, description in _LIMITS.items():
            parser.add_argument("--" + name.replace("_", "-"), help=description)


def _count(text):
    value = loads_json(text, limits=JSONLimits(max_bytes=2048, max_integer_bits=4096))
    if type(value) is not int or not 0 <= value < 2**63:
        raise ValueError("expected a nonnegative bounded integer")
    return value


def _shape(n, mx, mz, limits):
    if max(n, mx, mz) > limits.max_axis:
        raise WorkLimitExceeded("physical code exceeds max_axis")
    if n * (mx + mz) + mx * mz > limits.max_matrix_bits:
        raise WorkLimitExceeded("physical checks and validation exceed max_matrix_bits")


def _code(data, limits):
    if data.get("schema") != io.SCHEMA or data.get("kind") not in ("css", "stabilizer"):
        raise ValueError("expected positive CSS or signed stabilizer code")
    n = data.get("n")
    if data["kind"] == "css":
        x, z = data.get("hx"), data.get("hz")
    else:
        # Each signed generator has two binary blocks and the commutation check has m² pairs.
        x = z = data.get("generators")
    if type(n) is not int or n < 0 or type(x) is not list or type(z) is not list:
        raise ValueError("invalid code dimensions or generator list")
    _shape(n, len(x), len(z), limits)
    return io.from_dict(data, max_qubits=limits.max_axis, max_checks=limits.max_axis,
                        max_bits=limits.max_matrix_bits)


def _source(path, wire, limits, remaining):
    data = load_json(path, limits=wire)
    if type(data) is not dict:
        raise ValueError("expected a code or construction object")
    if data.get("schema") != records.SCHEMA:
        return _code(data, limits), remaining
    orders = data.get("orders")
    if (type(orders) is not list or len(orders) != 1 or type(orders[0]) is not int or orders[0] < 1
            or any(type(data.get(k)) is not dict or data[k].get("shape") != [1, 1] for k in ("a", "b"))):
        raise ValueError("support profiles require two scalar seeds over one cyclic group")
    _shape(2 * orders[0], orders[0], orders[0], limits)
    lift = construction_input(data, wire, max_factors=1)
    cost = comparison_units(lift)
    if cost > remaining:
        raise WorkLimitExceeded("ordered row comparison exceeds max_lift_comparison_units")
    code = lift.lower(max_sites=limits.max_axis, max_bits=limits.max_matrix_bits, max_blocks=4)
    check_lift(lift, code)
    return code, remaining - cost


def _action(args):
    from qeclang.analysis.stabilizer_support import (
        SupportLimits, certify_support_comparison, certify_support_profile,
        check_support_comparison, check_support_profile,
    )
    limits = SupportLimits(**{key: _count(getattr(args, key)) for key in _LIMITS
                              if getattr(args, key) is not None})
    cap = _count(args.max_input_bytes)
    wire = JSONLimits(max_bytes=cap, max_string_length=cap, max_integer_bits=4096)
    units = _count(args.max_lift_comparison_units)
    verb = args.support_verb
    if verb in ("profile", "inspect"):
        code, _ = _source(args.source, wire, limits, units)
        if verb == "profile":
            return certify_support_profile(code, limits=limits)
        return check_support_profile(code, load_json(args.receipt, limits=wire), limits=limits)
    left, remaining = _source(args.left, wire, limits, units)
    right, _ = _source(args.right, wire, limits, remaining)
    if verb == "compare":
        return certify_support_comparison(left, right, limits=limits)
    return check_support_comparison(left, right, load_json(args.receipt, limits=wire), limits=limits)


def run(args):
    try:
        result = _action(args)
    except (JSONLimitExceeded, WorkLimitExceeded) as exc:
        result = {"status": "budget_exhausted", "reason": str(exc)}
    except (ValueError, TypeError, KeyError, OSError, OverflowError, RecursionError) as exc:
        result = {"status": "invalid_request", "reason": str(exc)}
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 0 if result["status"] in ("certified", "checked", "inequivalent", "unresolved") else 2
