"""Count fixed-weight cyclic presentations and screen eligible distance targets."""
from dataclasses import replace
import json
from pathlib import Path

from qeclang.algebra.polynomial import WorkLimitExceeded
from qeclang.workflow.json_input import JSONLimitExceeded, JSONLimits, load_json
from . import rate_optimum
from .cyclic_domain import _integer


_LIMITS = {
    "max_order": "maximum cyclic order",
    "max_terms": "maximum terms per seed",
    "max_supports": "support enumeration allowance",
    "max_groups": "maximum number of gcd classes per census histogram",
    "max_products": "divisor group pairing allowance",
    "max_bits": "bit allowance for symbolic workspace",
    "max_steps": "rate census arithmetic allowance",
}
_SCREEN = ("screen", "inspect-screen", "representative")


def register(commands):
    root = commands.add_parser("cyclic-rate", help="count cyclic dimensions and screen distance targets")
    verbs = root.add_subparsers(dest="rate_verb", required=True)
    census = verbs.add_parser("census", help="count exact common divisors and eligible support pairs")
    inspect = verbs.add_parser("inspect", help="independently verify a logical dimension census")
    domain = verbs.add_parser("domain", help="export one verified divisor domain for cyclic-domain",
                              description="Export a domain after checking the census. Different minimal "
                                          "divisors can cover some of the same presentations.")
    screen = verbs.add_parser("screen", help="rule out distance targets across eligible cyclic domains",
                              description="Count positive-dimensional pairs meeting min_k that remain "
                                          "open after applying domain upper bounds. An open pair need "
                                          "not attain the target.")
    verify = verbs.add_parser("inspect-screen", help="verify the distance screen and its overlap counts")
    representative = verbs.add_parser("representative", help="export one verified group representative",
                                      description="Use the group position in a screen. A census domain "
                                                  "index belongs to the separate cyclic-rate domain command.")
    for parser in (census, inspect, domain, screen, verify, representative):
        parser.add_argument("spec", type=Path, help="qeclang.cyclic_rate_spec.v1 specification")
        parser.add_argument("--max-input-bytes", help="maximum bytes per JSON file")
        for name, description in _LIMITS.items():
            parser.add_argument("--" + name.replace("_", "-"), help=description)
    for parser in (inspect, domain):
        parser.add_argument("receipt", type=Path, help="saved cyclic-rate census result")
    domain.add_argument("index", help="zero-based index in the list of minimal eligible divisors")
    for parser in (domain, representative):
        parser.add_argument("--unanchored", action="store_true", help="include supports without exponent zero")
    screen.add_argument("--target", required=True, metavar="D", help="test for distance at least D")
    screen.add_argument("--census", type=Path, help="reuse a prior census after verifying it")
    screen.add_argument("--max-bound-candidates", help="total additional Gray-code words across groups")
    for parser in (screen, verify, representative):
        parser.add_argument("--max-action-steps", help="work allowance for cyclic unit substitutions")
        parser.add_argument("--max-class-steps", help="work allowance for counting covered gcd classes")
        parser.add_argument("--max-bound-steps", help="shared work allowance for distance bounds")
    for parser in (verify, representative):
        parser.add_argument("screen", type=Path, help="saved cyclic-rate screen result")
    verify.add_argument("--target", metavar="D", help="require this target in the supplied screen")
    representative.add_argument("group_index", help="zero-based group position in the verified screen")
    rate_optimum.register(verbs)


def _screen_action(args, rate, cap):
    from qeclang.constructions.cyclic_rate import CyclicRateSpec
    from qeclang.experiments.rate_screen import RateScreenLimits, check_rate_screen, screen_cyclic_rate

    base = RateScreenLimits(rate=rate)
    wire = base.wire if cap is None else replace(base.wire, max_bytes=cap)
    bound = {}
    if args.max_bound_steps is not None:
        bound["max_steps"] = _integer(args.max_bound_steps)
    if args.rate_verb == "screen" and args.max_bound_candidates is not None:
        bound["max_candidates"] = _integer(args.max_bound_candidates)
    work = {name: _integer(getattr(args, name)) for name in ("max_action_steps", "max_class_steps")
            if getattr(args, name) is not None}
    limits = replace(base, wire=wire, bound=replace(base.bound, **bound), **work)
    target = _integer(args.target) if getattr(args, "target", None) is not None else None
    if target is not None and not 1 <= target < 2**63:
        raise ValueError("target distance must be a positive bounded integer")
    spec = CyclicRateSpec.from_dict(load_json(args.spec, limits=wire))
    if args.rate_verb == "screen":
        census = None
        if args.census is not None:
            census = load_json(args.census, limits=wire)
            if type(census) is not dict:
                raise ValueError("expected a saved cyclic rate census")
        result = screen_cyclic_rate(spec, target=target, census=census, limits=limits)
        return result, result["status"] == "screened"

    index = _integer(args.group_index) if args.rate_verb == "representative" else None
    if index is not None and index < 0:
        raise ValueError("group index must be nonnegative")
    result = check_rate_screen(spec, load_json(args.screen, limits=wire), target=target, limits=limits)
    if index is None or result["status"] != "checked":
        return result, result["status"] == "checked"
    if index >= len(result["groups"]):
        raise ValueError("index outside the verified list of screen groups")
    return {**result["groups"][index]["representative"], "anchored": not args.unanchored}, True


def _action(args):
    if args.rate_verb in rate_optimum.VERBS:
        return rate_optimum.run(args, _integer)
    from qeclang.constructions.cyclic_domain import CyclicDivisorSpec
    from qeclang.constructions.cyclic_rate import (
        CyclicRateSpec, RateLimits, certify_cyclic_rate, check_cyclic_rate,
    )
    limits = RateLimits(**{name: _integer(getattr(args, name)) for name in _LIMITS
                           if getattr(args, name) is not None})
    cap = _integer(args.max_input_bytes) if args.max_input_bytes is not None else None
    if args.rate_verb in _SCREEN:
        return _screen_action(args, limits, cap)
    cap = 8_000_000 if cap is None else cap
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
