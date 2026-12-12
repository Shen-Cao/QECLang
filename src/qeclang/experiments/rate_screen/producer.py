"""Produce one conditional upper per cyclic unit group and resolve overlaps by exact gcd."""
from copy import deepcopy
from dataclasses import replace

from qeclang.algebra.polynomial import ArithmeticBudget, WorkLimitExceeded
from qeclang.analysis.divisor_bound import certify_divisor_bound
from qeclang.constructions.cyclic_rate import certify_cyclic_rate, check_cyclic_rate
from qeclang.constructions.cyclic_rate.units import group_divisors
from qeclang.workflow.json_input import JSONLimitExceeded, validate_json_data
from .model import RateScreenLimits, group_fields, report, representative, summarize, validate_target


def _census(spec, census, limits, used):
    if census is None:
        row = verify = certify_cyclic_rate(spec, limits=limits.rate)
    else:
        validate_json_data(census, limits=limits.wire)
        row = deepcopy(census)
        verify = check_cyclic_rate(spec, row, limits=limits.rate)
    used["census_steps"] = verify["steps"]
    if verify["status"] == "budget_exhausted":
        raise WorkLimitExceeded(verify["reason"])
    if verify["status"] not in ("certified", "checked"):
        raise ValueError(verify["reason"] or "unverified cyclic rate census")
    return row


def _bounds(spec, target, domains, partitions, limits, used):
    groups = []
    for maps in partitions:
        remaining = len(partitions) - len(groups)
        # Share unused allowance forward, reserving a share for every later divisor.
        policy = replace(limits.bound,
                         max_steps=(limits.bound.max_steps - used["bound_steps"]) // remaining,
                         max_candidates=(limits.bound.max_candidates - used["candidates"]) // remaining)
        domain = representative(spec, domains, maps)
        result = certify_divisor_bound(domain, target=target, limits=policy)
        used["bound_steps"] += result["steps"]
        used["candidates"] += result["candidates"]
        if result["status"] == "bounded":
            upper, proof = result["upper_bound"], result
        elif result["status"] in ("unavailable", "budget_exhausted"):
            upper, proof = 2 * spec.order, None
        else:
            raise ValueError(result["reason"] or "invalid common upper")
        groups.append({**group_fields(domain, maps, upper, target), "bound": proof})
    return groups


def screen_cyclic_rate(spec, *, target, census=None, limits=RateScreenLimits()):
    """Bound all positive-dimensional members satisfying a minimum k requirement.

    A supplied census is rechecked before use. Unavailable conditional words
    leave the physical width as the ceiling on their group.
    """
    validate_target(target)
    out = report(spec, limits)
    work = out["usage"]
    actions = ArithmeticBudget(limits.max_action_steps)
    classes = ArithmeticBudget(limits.max_class_steps)
    try:
        data = _census(spec, census, limits, work)
        partitions = group_divisors(spec.order, data["domains"], actions)
        groups = _bounds(spec, target, data["domains"], partitions, limits, work)
        facts = summarize(spec, data, groups, target, classes)
        work.update(action_steps=actions.used, class_steps=classes.used)
        result = {**out, "status": "screened", "target": target, "census": data, "groups": groups,
                  "census_origin": "generated" if census is None else "imported", **facts}
        return validate_json_data(result, limits=limits.wire)
    except (WorkLimitExceeded, JSONLimitExceeded) as exc:
        out.update(status="budget_exhausted", reason=str(exc))
    except (TypeError, ValueError, KeyError) as exc:
        out["reason"] = str(exc)
    work.update(action_steps=actions.used, class_steps=classes.used)
    return out
