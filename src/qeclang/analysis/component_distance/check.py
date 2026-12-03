"""Offline scientific inspection of a direct-sum child-distance receipt."""
from dataclasses import asdict

from qeclang.algebra.polynomial import WorkLimitExceeded
from qeclang.constructions.cyclic_components import UnsupportedComponents
from ..cyclic_quotient.physical import keys
from .child import inspect_child
from .model import (INSPECTION_SCHEMA, PARAMETERS, SCHEMA, ComponentDistanceLimits, bind_claim,
                    bind_factor, report, same)
from .transport import admit_factor

_IDENTITY = ("source", "child", "parent_order", "child_order", "copies", "n")
_CLAIMS = (*PARAMETERS, "d_x", "d_z", "child_claim", "evidence")
_REFUSALS = ("invalid_record", "unsupported", "budget_exhausted")


def _require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _counter_tree(value, example):
    if type(example) is dict:
        return keys(value, tuple(example)) and all(_counter_tree(value[k], v) for k, v in example.items())
    if example is None:  # Optional historical orbit work.
        if value is None:
            return True
        required = ("algebra_steps", "transitions", "state_visits", "candidates", "orbit_steps",
                    "peak_traceback_entries", "record_bytes")
        return (type(value) is dict and len(value) <= len(required)+1 and all(k in value for k in required)
                and all(k in (*required, "starts_completed") and type(v) is int and 0 <= v < 2**63
                        for k, v in value.items()))
    return type(value) is int and 0 <= value < 2**63


def _costs(used, limits):
    _require(used["factor_production_steps"] <= limits["factor"]["max_steps"]
             and used["factor_verification_steps"] <= limits["factor"]["max_steps"],
             "reported parent factor work exceeds its historical cap")
    orbit = limits["orbit"]
    for stage in (used, used["verification"]):
        _require(stage["binomial_steps"] <= limits["binomial"]["max_steps"]
                 and stage["chart_steps"] <= orbit["trellis"]["quotient"]["max_steps"],
                 "reported child preparation exceeds its historical cap")
        work = stage["orbit"]
        if work is not None:
            for key in ("algebra_steps", "transitions", "state_visits", "orbit_steps", "candidates", "record_bytes"):
                _require(work[key] <= orbit["max_"+key], "reported child orbit work exceeds its historical cap")
            _require(work["peak_traceback_entries"] <= orbit["trellis"]["max_traceback_entries"],
                     "reported child traceback exceeds its historical cap")


def _claimed_interval(receipt, relation):
    """Reject structurally contradictory declarations before any more costly proof replay."""
    child = receipt["child_claim"]
    _require(keys(child, PARAMETERS) and all(type(child[k]) is int for k in ("n", "k", "rank_x", "rank_z")),
             "invalid child parameter fields")
    _require(child["n"] == 2*relation.child_order and 0 <= child["rank_x"] == child["rank_z"] <= relation.child_order
             and child["k"] == child["n"]-child["rank_x"]-child["rank_z"], "inconsistent child dimension or ranks")
    for name in ("k", "rank_x", "rank_z"):
        _require(same(receipt[name], child[name]*relation.copies), "parent dimensions disagree with its copy count")
    if child["k"]:
        lo, hi = child["lower_bound"], child["upper_bound"]
        floor = 2 if relation.a_support and relation.b_support else 1
        _require(type(lo) is int and type(hi) is int and floor <= lo <= hi <= child["n"],
                 "invalid finite child distance interval")
        distance = lo if lo == hi else None
        expected = "exact" if lo == hi else "bounded"
    else:
        _require(child["lower_bound"] is None and child["upper_bound"] is None, "k=0 has no finite logical bounds")
        distance, expected = None, "no_logicals"
    _require(same(child["distance"], distance) and receipt["status"] == expected
             and receipt["evidence"] == ("finite_interval" if child["k"] else "no_logicals")
             and all(same(receipt[k], child[k]) for k in ("lower_bound", "upper_bound", "distance"))
             and same(receipt["d_x"], distance) and same(receipt["d_z"], distance),
             "claimed parent and child distance statuses or endpoints disagree")


def check_component_distance(lift, receipt, *, limits=ComponentDistanceLimits()):
    """Recompute the direct-sum relation and child facts using independent reader limits.

    A late resource refusal may expose a checked structural relation and a
    weaker verified interval. Invalid records never release a distance.
    Historical counters describe the producer's execution.
    """
    out = report(INSPECTION_SCHEMA, limits)
    used = out["usage"]
    try:
        _require(keys(receipt, tuple(out)) and receipt["schema"] == SCHEMA, "invalid component distance envelope")
        _require(_counter_tree(receipt["usage"], used) and _counter_tree(receipt["limits"], asdict(limits)),
                 "invalid component distance accounting metadata")
        _costs(receipt["usage"], receipt["limits"])
        status = receipt["status"]
        cert = receipt["factor_certificate"]
        if cert is None:
            _require(status in _REFUSALS and type(receipt["reason"]) is str and receipt["reason"]
                     and all(receipt[k] is None for k in (*_IDENTITY, *_CLAIMS, "child_evidence", "backend")),
                     "unadmitted factor claims scientific evidence")
            return {**out, "status": "no_evidence", "reason": "no checked component relation retained"}
        relation = admit_factor(lift, cert, limits, used)
        bind_factor(out, relation)
        _require(all(same(receipt[k], out[k]) for k in _IDENTITY), "receipt identifies a different parent or component")
        historical = receipt["limits"]["factor"]
        _require(receipt["usage"]["factor_verification_steps"] == used["factor_verification_steps"]
                 and out["n"].bit_length() <= historical["max_integer_bits"]
                 and len(relation.a_support)+len(relation.b_support) <= historical["max_terms"],
                 "reported parent factor policy or verification count is inconsistent")
        if receipt["child_evidence"] is None:
            _require(status in _REFUSALS and type(receipt["reason"]) is str and receipt["reason"]
                     and all(same(receipt[k], out[k]) for k in _CLAIMS),
                     "a factor without child evidence claims additional parameters")
            if status == "invalid_record":
                return {**out, "status": "invalid_record", "reason": "producer rejected its input"}
            _require(receipt["backend"] in ("analytic", "binomial", "orbit"), "invalid refused child backend")
            return {**out, "status": "checked", "backend": receipt["backend"],
                    "reason": "verified the factorization; no child distance evidence was retained"}

        ev = receipt["child_evidence"]
        _require(type(ev) is dict and receipt["backend"] == ev.get("backend"), "child backend binding differs")
        _claimed_interval(receipt, relation)
        out["backend"] = receipt["backend"]
        try:
            child = inspect_child(relation, ev, limits, used["verification"])
        except UnsupportedComponents as exc:
            raise ValueError("child evidence is incompatible with its declared backend") from exc
        bind_claim(out, relation, child.claim)
        if child.interrupted:
            _require(all(same(receipt[k], out[k]) for k in ("rank_x", "rank_z", "k"))
                     and (not out["k"] or (receipt["lower_bound"] <= out["upper_bound"]
                                         and out["lower_bound"] <= receipt["upper_bound"])),
                     "the independently admitted child contradicts the stated parameters")
            out.update(status="budget_exhausted", reason=child.interrupted)
            return out
        _require(status == out["status"] and all(same(receipt[k], out[k]) for k in _CLAIMS),
                 "declared parent or child parameters differ from the verified direct-sum result")
        _require((status == "bounded" and type(receipt["reason"]) is str and bool(receipt["reason"])) or
                 (status != "bounded" and receipt["reason"] is None), "invalid finite-result reason")
        out.update(status="checked", reason=None)
    except WorkLimitExceeded as exc:
        out.update(status="budget_exhausted", reason=str(exc))
    except UnsupportedComponents as exc:
        out.update(status="unsupported", reason=str(exc))
    except (ValueError, KeyError, TypeError) as exc:
        # Conflicting scientific claims must not survive the rejection.
        out = {**report(INSPECTION_SCHEMA, limits), "status": "invalid_record", "reason": str(exc), "usage": used}
    return out
