"""Count fixed-weight scalar cyclic presentations by logical dimension."""
import json
from pathlib import Path

from qeclang.algebra.polynomial import WorkLimitExceeded
from qeclang.workflow.json_input import JSONLimitExceeded, JSONLimits, load_json
from .cyclic_domain import _integer


_LIMITS = {
    "max_order": "maximum cyclic order",
    "max_terms": "maximum terms per seed",
    "max_supports": "support enumeration allowance",
    "max_groups": "maximum number of divisor groups",
    "max_products": "divisor group pairing allowance",
    "max_bits": "bit allowance for symbolic workspace",
    "max_steps": "arithmetic work allowance",
}


def register(commands):
    root = commands.add_parser("cyclic-rate", help="count cyclic presentations by their logical dimension")
    verbs = root.add_subparsers(dest="rate_verb", required=True)
    census = verbs.add_parser("census", help="count exact common divisors and eligible support pairs")
    inspect = verbs.add_parser("inspect", help="independently verify a logical dimension census")
    domain = verbs.add_parser("domain", help="export one verified divisor domain for cyclic-domain",
                              description="Export a domain after checking the census. Different minimal "
                                          "divisors can cover some of the same presentations.")
    for parser in (census, inspect, domain):
        parser.add_argument("spec", type=Path, help="qeclang.cyclic_rate_spec.v1 specification")
        parser.add_argument("--max-input-bytes", default="8000000", help="maximum bytes per JSON file")
        for name, description in _LIMITS.items():
            parser.add_argument("--" + name.replace("_", "-"), help=description)
    for parser in (inspect, domain):
        parser.add_argument("receipt", type=Path, help="saved cyclic-rate census result")
    domain.add_argument("index", help="zero-based index in the list of minimal eligible divisors")
    domain.add_argument("--unanchored", action="store_true",
                        help="include supports without exponent zero")


def _action(args):
    from qeclang.constructions.cyclic_domain import CyclicDivisorSpec
    from qeclang.constructions.cyclic_rate import (
        CyclicRateSpec, RateLimits, certify_cyclic_rate, check_cyclic_rate,
    )
    limits = RateLimits(**{name: _integer(getattr(args, name)) for name in _LIMITS
                           if getattr(args, name) is not None})
    cap = _integer(args.max_input_bytes)
    wire = JSONLimits(max_bytes=cap, max_integer_bits=4096, max_string_length=cap)
    spec = CyclicRateSpec.from_dict(load_json(args.spec, limits=wire))
    if args.rate_verb == "census":
        result = certify_cyclic_rate(spec, limits=limits)
        return result, result["status"] == "certified"

    index = _integer(args.index) if args.rate_verb == "domain" else None
    if index is not None and index < 0:
        raise ValueError("domain index must be nonnegative")
    result = check_cyclic_rate(spec, load_json(args.receipt, limits=wire), limits=limits)
    if index is None or result["status"] != "checked":
        return result, result["status"] == "checked"
    if index >= len(result["domains"]):
        raise ValueError("index outside the verified list of minimal eligible divisors")
    divisor = int(result["domains"][index]["divisor"], 16)
    domain = CyclicDivisorSpec(spec.order, divisor, spec.weight_a, spec.weight_b,
                               anchored=not args.unanchored)
    return domain.to_dict(), True


def run(args):
    try:
        result, ok = _action(args)
    except (JSONLimitExceeded, WorkLimitExceeded) as exc:
        result, ok = {"status": "budget_exhausted", "reason": str(exc)}, False
    except (ValueError, TypeError, KeyError, OSError, OverflowError, RecursionError) as exc:
        result, ok = {"status": "invalid_request", "reason": str(exc)}, False
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 0 if ok else 2
