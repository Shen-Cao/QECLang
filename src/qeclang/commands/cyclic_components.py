"""Factor, map and analyze direct sums of scalar cyclic constructions."""
from dataclasses import replace
import json

from qeclang.algebra.polynomial import WorkLimitExceeded
from qeclang.cli_structured import construction_input
from qeclang.constructions.records import canonical_json, to_dict
from qeclang.workflow.cyclic_component import component_program
from qeclang.workflow.json_input import JSONLimitExceeded, JSONLimits, load_json


def register(commands):
    root = commands.add_parser("cyclic-components", help="factor repeated cyclic components before physical analysis")
    sub = root.add_subparsers(dest="component_verb", required=True)
    factor = sub.add_parser("factor", help="certify normalized component seeds and their original label maps")
    check = sub.add_parser("check", help="check a direct-sum decomposition against its original construction")
    embed = sub.add_parser("embed", help="map a component support to original site or check labels")
    project = sub.add_parser("project", help="locate original labels in their copies and local coordinates")
    solve = sub.add_parser("distance", help="analyze one component and transport its ranks and distance")
    reuse = sub.add_parser("transport", help="reuse archived child evidence on a matching direct-sum decomposition")
    inspect = sub.add_parser("inspect-distance", help="independently check a transported component result")
    for parser in (factor, check, embed, project, solve, reuse, inspect):
        parser.add_argument("manifest", help="original scalar cyclic construction")
        parser.add_argument("--max-input-bytes", type=int, default=8_000_000, help="maximum bytes per JSON input")
        for name in ("max-integer-bits", "max-terms", "max-factor-steps", "max-map-indices"):
            parser.add_argument("--" + name, type=int)
    factor.add_argument("--format", choices=("receipt", "certificate", "child", "program"), default="receipt")
    for parser in (check, embed, project, reuse):
        parser.add_argument("factor", help="factor certificate or producer receipt")
    for parser in (embed, project):
        parser.add_argument("--kind", choices=("qubit", "x_check", "z_check"), default="qubit")
        parser.add_argument("--labels", type=int, nargs="*", required=True, help="sorted distinct physical labels")
    embed.add_argument("--component", type=int, required=True)
    solve.add_argument("--factor", help="optional previously saved factor certificate")
    for parser in (solve, reuse):
        parser.add_argument("--backend", choices=("auto", "analytic", "binomial", "orbit"), default="auto")
    reuse.add_argument("child_evidence", help="archived component evidence or an earlier component-distance receipt")
    inspect.add_argument("receipt")
    for parser in (solve, reuse, inspect):
        parser.add_argument("--max-child-order", type=int, help="maximum order for the child's polynomial quotient")
        for name in ("max-child-steps", "max-orbits", "max-candidates", "max-orbit-steps",
                     "max-span", "max-total-transitions", "max-total-state-visits"):
            parser.add_argument("--" + name, type=int)


def _overrides(args, mapping):
    return {key: getattr(args, option) for option, key in mapping.items() if getattr(args, option) is not None}


class _InvalidReceipt(ValueError):
    """A producer envelope disagrees with the factor certificate it contains."""


def _factor_certificate(raw):
    if type(raw) is not dict or "certificate" not in raw:
        return raw
    cert = raw["certificate"]
    if (raw.get("schema") != "qeclang.cyclic_component_factorization.v1" or raw.get("status") != "factored"
            or type(cert) is not dict):
        raise _InvalidReceipt("expected a successful cyclic component factor certificate")
    for key in ("source", "child", "parent_order", "child_order", "copies", "origin_a", "origin_b"):
        if key not in raw or key not in cert or canonical_json(raw[key]) != canonical_json(cert[key]):
            raise _InvalidReceipt(f"factor result {key} differs from its certificate")
    return cert


def _analysis_limits(args, factor):
    from qeclang.analysis.component_distance import ComponentDistanceLimits
    base = ComponentDistanceLimits()
    orbit = base.orbit
    quotient = replace(orbit.trellis.quotient, **_overrides(args, {"max_terms": "max_terms", "max_child_order": "max_order",
                                                                   "max_child_steps": "max_steps"}))
    trellis = replace(orbit.trellis, quotient=quotient, **_overrides(args, {"max_span": "max_span"}))
    orbit = replace(orbit, trellis=trellis, **_overrides(args, {"max_orbits": "max_orbits",
                    "max_candidates": "max_candidates", "max_orbit_steps": "max_orbit_steps",
                    "max_total_transitions": "max_transitions", "max_total_state_visits": "max_state_visits",
                    "max_child_steps": "max_algebra_steps"}))
    binomial = replace(base.binomial, **_overrides(args, {"max_integer_bits": "max_integer_bits",
                                                         "max_child_steps": "max_steps"}))
    return replace(base, factor=factor, orbit=orbit, binomial=binomial)


def _action(args, lift, policy, read):
    from qeclang.constructions.cyclic_components import (
        admit_cyclic_components, check_cyclic_components, factor_cyclic_components,
    )
    verb = args.component_verb
    if verb in ("distance", "transport", "inspect-distance"):
        from qeclang.analysis.component_distance import certify_component_distance, check_component_distance
        limits = _analysis_limits(args, policy)
        if verb == "inspect-distance":
            row = check_component_distance(lift, read(args.receipt), limits=limits)
            return row, row["status"] == "checked"
        if verb == "transport":
            from qeclang.analysis.component_distance import transport_component_distance
            from qeclang.analysis.component_distance.model import SCHEMA
            previous = read(args.child_evidence)
            child = previous.get("child_evidence") if type(previous) is dict and previous.get("schema") == SCHEMA else previous
            row = transport_component_distance(lift, _factor_certificate(read(args.factor)), child,
                                               backend=args.backend, limits=limits)
            return row, row["status"] in ("exact", "no_logicals")
        cert = _factor_certificate(read(args.factor)) if args.factor else None
        row = certify_component_distance(lift, factor_certificate=cert, backend=args.backend, limits=limits)
        return row, row["status"] in ("exact", "no_logicals")
    if verb == "factor":
        row = factor_cyclic_components(lift, limits=policy)
        if row["status"] != "factored":
            return row, False
        cert = row["certificate"]
        if args.format == "program":
            return component_program(lift, cert), True
        if args.format == "child":
            return to_dict(admit_cyclic_components(lift, cert, limits=policy).child), True
        return (cert if args.format == "certificate" else row), True
    cert = _factor_certificate(read(args.factor))
    if verb == "check":
        row = check_cyclic_components(lift, cert, limits=policy)
        return row, row["status"] == "checked"
    relation = admit_cyclic_components(lift, cert, limits=policy)
    if verb == "embed":
        labels = relation.embed(args.component, args.labels, kind=args.kind, max_indices=policy.max_map_indices)
    else:
        labels = relation.project(args.labels, kind=args.kind, max_indices=policy.max_map_indices)
    return {"status": "mapped", "kind": args.kind, "source": cert["source"], "labels": labels}, True


def run(args):
    from qeclang.constructions.cyclic_components import ComponentLimits
    try:
        policy = ComponentLimits(**_overrides(args, {"max_factor_steps": "max_steps", "max_terms": "max_terms",
                                 "max_integer_bits": "max_integer_bits", "max_map_indices": "max_map_indices"}))
        wire = JSONLimits(max_integer_bits=4096, max_bytes=args.max_input_bytes, max_string_length=args.max_input_bytes)

        def read(path):
            return load_json(path, limits=wire)

        result, ok = _action(args, construction_input(read(args.manifest), wire), policy, read)
    except (JSONLimitExceeded, WorkLimitExceeded) as exc:
        result, ok = {"status": "budget_exhausted", "reason": str(exc)}, False
    except _InvalidReceipt as exc:
        result, ok = {"status": "invalid_record", "reason": str(exc)}, False
    except (OSError, KeyError, ValueError, TypeError) as exc:
        result, ok = {"status": "invalid_request", "reason": str(exc)}, False
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 0 if ok else 2
