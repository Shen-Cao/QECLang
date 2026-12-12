"""Check a rate census, domain bijections and conditional rejection counts."""
from copy import deepcopy
from dataclasses import fields, replace

from qeclang.algebra.polynomial import ArithmeticBudget, WorkLimitExceeded
from qeclang.analysis.cyclic_quotient.physical import keys, require
from qeclang.analysis.divisor_bound import DivisorBoundLimits, check_divisor_bound
from qeclang.constructions.cyclic_rate import CyclicRateSpec, RateLimits, check_cyclic_rate
from qeclang.constructions.cyclic_rate.units import check_divisor_groups
from qeclang.workflow.json_input import JSONLimitExceeded, JSONLimits, canonical_json, validate_json_data
from .model import (
    FACTS, SCHEMA, RateScreenLimits, group_fields, report, representative, summarize, validate_target,
)


def _policy(cls, data):
    require(keys(data, tuple(f.name for f in fields(cls))), "invalid historical policy fields")
    return cls(**data)


def _header(spec, row, target, limits):
    shape = report(spec, limits)
    require(keys(row, shape) and row["schema"] == SCHEMA and CyclicRateSpec.from_dict(row["spec"]) == spec,
            "invalid screen schema or rate specification")
    policy = row["limits"]
    require(keys(policy, shape["limits"]), "invalid historical screen limits")
    historical = RateScreenLimits(**{**policy, "rate": _policy(RateLimits, policy["rate"]),
                                    "bound": _policy(DivisorBoundLimits, policy["bound"]),
                                    "wire": _policy(JSONLimits, policy["wire"])})
    maxima = dict(census_steps=historical.rate.max_steps, action_steps=historical.max_action_steps,
                  bound_steps=historical.bound.max_steps, candidates=historical.bound.max_candidates,
                  class_steps=historical.max_class_steps)
    used = row["usage"]
    require(keys(used, maxima) and all(type(used[k]) is int and 0 <= used[k] <= v for k, v in maxima.items()),
            "invalid historical screen charges")
    if row["status"] in ("invalid_record", "budget_exhausted"):
        require(all(row[k] is None for k in (*FACTS, "census", "census_origin", "target"))
                and row["groups"] == [] and type(row["reason"]) is str and row["reason"],
                "failed rate screen claims evidence")
        return False
    validate_target(row["target"])
    if target is not None:
        validate_target(target)
        require(target == row["target"], "screen has a different distance target")
    require(row["status"] == "screened" and row["reason"] is None
            and row["census_origin"] in ("generated", "imported"), "invalid successful screen status")
    return True


def _groups(spec, census, row, limits, used, actions):
    raw = row["groups"]
    domains = census["domains"]
    names = ("representative", "maps", "upper_bound", "verdict", "bound")
    require(type(raw) is list and len(raw) <= len(domains) and all(keys(g, names) for g in raw),
            "invalid rate screen group list")
    check_divisor_groups(spec.order, domains, [g["maps"] for g in raw], actions)
    spent = candidates = 0
    checked = []
    for item in raw:
        maps = item["maps"]
        domain = representative(spec, domains, maps)
        bound = item["bound"]
        upper = 2 * spec.order
        if bound is not None:
            policy = replace(limits.bound, max_steps=limits.bound.max_steps-used["bound_steps"])
            proof = check_divisor_bound(domain, bound, target=row["target"], limits=policy)
            used["bound_steps"] += proof["steps"]
            if proof["status"] == "budget_exhausted":
                raise WorkLimitExceeded(proof["reason"])
            require(proof["status"] == "checked", proof["reason"] or "invalid group upper bound")
            upper = proof["upper_bound"]
            spent += bound["steps"]
            candidates += bound["candidates"]
        fields = group_fields(domain, deepcopy(maps), upper, row["target"])
        require(all(canonical_json(item[k]) == canonical_json(v) for k, v in fields.items()),
                "group representative or ceiling differs from verified premises")
        checked.append(fields)
    require(spent <= row["usage"]["bound_steps"] and candidates == row["usage"]["candidates"],
            "historical bounds disagree with retained candidate counts or work")
    return checked


def check_rate_screen(spec, receipt, *, target=None, limits=RateScreenLimits()):
    """Check a whole-domain screen without scanning units or classical codewords."""
    out = report(spec, limits, inspect=True)
    used = out["usage"]
    actions = ArithmeticBudget(limits.max_action_steps)
    classes = ArithmeticBudget(limits.max_class_steps)
    try:
        validate_json_data(receipt, limits=limits.wire)
        if not _header(spec, receipt, target, limits):
            return {**out, "status": "no_evidence", "reason": "no retained rate screen"}
        census = check_cyclic_rate(spec, receipt["census"], limits=limits.rate)
        used["census_steps"] = census["steps"]
        if census["status"] == "budget_exhausted":
            raise WorkLimitExceeded(census["reason"])
        require(census["status"] == "checked", census["reason"] or "missing rate census")
        generated = receipt["census_origin"] == "generated"
        expected_steps = receipt["census"]["steps"] if generated else census["steps"]
        require(receipt["usage"]["census_steps"] == expected_steps,
                "screen work differs from the declared census operation")
        if generated:
            require(canonical_json(receipt["limits"]["rate"]) == canonical_json(receipt["census"]["limits"]),
                    "generated census has a different declared policy")
        groups = _groups(spec, census, receipt, limits, used, actions)
        facts = summarize(spec, census, groups, receipt["target"], classes)
        require(receipt["usage"]["class_steps"] == classes.used
                and all(canonical_json(receipt[k]) == canonical_json(v) for k, v in facts.items()),
                "class counts, work or distance target verdict disagree")
        out.update(status="checked", groups=groups, target=receipt["target"], **facts)
    except (JSONLimitExceeded, WorkLimitExceeded) as exc:
        out.update(status="budget_exhausted", reason=str(exc))
    except (TypeError, ValueError, KeyError) as exc:
        out["reason"] = str(exc)
    used.update(action_steps=actions.used, class_steps=classes.used)
    return out
