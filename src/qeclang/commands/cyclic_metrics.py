"""Fixed-class and code-wide metric commands for scalar cyclic quotients."""
import argparse


_LOW_WEIGHT = ("low-weight", "inspect-low-weight")
_CHART_INPUT = ("minimize", "distance", "low-weight")
VERBS = ("minimize", "inspect-minimum", "materialize", "distance", "inspect-distance", "distance-witness",
         *_LOW_WEIGHT)
_TRELLIS = ("max_span", "max_states", "max_metric_entries", "max_transitions",
            "max_state_visits", "max_traceback_entries")
_ORBITS = ("max_candidates", "max_orbit_steps", "max_orbits", "max_algebra_steps", "max_record_bytes")


def register(sub, add_common):
    descriptions = (
        "minimize physical weight in one logical class",
        "verify a fixed-class attainable weight and any exact minimum",
        "emit an attained class representative and its physical dual",
        "bound the full quantum distance using nonzero logical shift orbits",
        "verify code-wide bounds, orbit periods and representative minima",
        "emit the winning physical upper witness from a code-distance receipt",
        "check for logicals through weight three using cyclic syndrome columns",
        "verify a symbolic low-weight distance certificate against the original seeds",
    )
    for name, description in zip(VERBS, descriptions, strict=True):
        parser = sub.add_parser(name, help=description)
        add_common(parser, site_limits=name not in _LOW_WEIGHT)
        if name in _CHART_INPUT:
            parser.add_argument("chart", help="bare chart certificate or producer receipt")
        else:
            parser.add_argument("receipt")
        if name == "minimize":
            parser.add_argument("--sector", choices=("x", "z"), required=True)
            parser.add_argument("--coordinates", nargs=2, metavar=("P", "Q"), required=True)
        if name in _LOW_WEIGHT:
            parser.add_argument("--max-low-weight-steps", type=int, help="work allowance beyond chart admission")
            parser.add_argument("--max-obligations", type=int, help="maximum low-weight proof obligations")
            if name == "low-weight":
                parser.add_argument("--through", type=int, choices=(1, 2, 3), default=3,
                                    help="largest support weight to check (default 3)")
        if name in ("minimize", "inspect-minimum", "distance", "inspect-distance"):
            for key in _TRELLIS:
                parser.add_argument("--" + key.replace("_", "-"), type=int)
        if name in ("distance", "inspect-distance"):
            for key in _ORBITS:
                parser.add_argument("--" + key.replace("_", "-"), type=int)
            parser.add_argument("--max-total-transitions", type=int, help="shared branch-evaluation allowance")
            parser.add_argument("--max-total-state-visits", type=int, help="shared state-visit allowance")
        elif name == "distance-witness":
            parser.add_argument("--max-algebra-steps", type=int, help="total work for the chart and physical witness")


def _options(args: argparse.Namespace, names):
    return {name: getattr(args, name) for name in names if getattr(args, name, None) is not None}


def run(args, lift, quotient, read, chart_input):
    verb = args.quotient_verb
    if verb in _CHART_INPUT:
        raw = read(args.chart)
        try:
            evidence = chart_input(raw)
        except ValueError as error:
            return {"status": "invalid_record", "reason": str(error)}, False
    else:
        evidence = read(args.receipt)
    if verb in _LOW_WEIGHT:
        from qeclang.analysis.cyclic_quotient.low_weight import (
            CyclicLowWeightLimits, certify_cyclic_low_weight, check_cyclic_low_weight,
        )
        options = _options(args, ("max_obligations",))
        if args.max_low_weight_steps is not None:
            options["max_steps"] = args.max_low_weight_steps
        limits = CyclicLowWeightLimits(quotient=quotient, **options)
        if verb == "low-weight":
            result = certify_cyclic_low_weight(lift, evidence, through=args.through, limits=limits)
            return result, result["status"] in ("exact", "no_logicals")
        result = check_cyclic_low_weight(lift, evidence, limits=limits)
        return result, result["status"] == "checked"

    from qeclang.analysis.cyclic_quotient.trellis import CosetTrellisLimits, minimize_cyclic_coset
    trellis = CosetTrellisLimits(quotient=quotient, **_options(args, _TRELLIS))
    if verb == "minimize":
        result = minimize_cyclic_coset(lift, evidence, sector=args.sector, coordinates=args.coordinates, limits=trellis)
        return result, result["status"] == "exact"
    if verb == "inspect-minimum":
        from qeclang.analysis.cyclic_quotient.trellis.check import check_cyclic_coset_minimum
        result = check_cyclic_coset_minimum(lift, evidence, limits=trellis)
        return result, result["status"] == "checked"
    if verb == "materialize":
        from qeclang.analysis.cyclic_quotient.trellis.materialize import materialize_cyclic_coset
        result = materialize_cyclic_coset(lift, evidence, limits=trellis)
        return result, result["status"] in ("logical", "zero_class")

    from qeclang.analysis.cyclic_quotient.distance import CyclicDistanceLimits, certify_cyclic_distance
    options = _options(args, _ORBITS)
    for key in ("transitions", "state_visits"):
        value = getattr(args, "max_total_" + key, None)
        if value is not None:
            options["max_" + key] = value
    limits = CyclicDistanceLimits(trellis=trellis, **options)
    if verb == "distance":
        result = certify_cyclic_distance(lift, evidence, limits=limits)
        return result, result["status"] in ("exact", "no_logicals")
    if verb == "inspect-distance":
        from qeclang.analysis.cyclic_quotient.distance.check import check_cyclic_distance
        result = check_cyclic_distance(lift, evidence, limits=limits)
        return result, result["status"] == "checked"
    from qeclang.analysis.cyclic_quotient.distance.materialize import materialize_cyclic_distance_witness
    result = materialize_cyclic_distance_witness(lift, evidence, limits=limits)
    return result, result["status"] == "logical"
