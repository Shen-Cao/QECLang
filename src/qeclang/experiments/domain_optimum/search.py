"""Search for matching lower and upper witnesses on a finite cyclic divisor domain."""
from dataclasses import asdict, replace
from random import Random

from qeclang.algebra.polynomial import WorkLimitExceeded
from qeclang.analysis.divisor_bound import certify_divisor_bound, check_divisor_bound
from qeclang.constructions.cyclic_domain import (
    CyclicDivisorSpec, build_cyclic_domain, certify_cyclic_choice, check_cyclic_count,
)
from qeclang.workflow.json_input import JSONLimitExceeded
from ..cyclic_portfolio import certify_cyclic_portfolio
from .model import SEARCH_SCHEMA, DomainSearchLimits
from .proof import certify_domain_optimum


SUMMARY = ("index", "n", "k", "source", "lower_bound", "upper_bound", "maximum",
           "member_lower", "member_upper", "member_distance")


def _indices(size, limit, seed):
    """Sample without replacement by swapping the prefix of a virtual permutation."""
    rng, swaps = Random(seed), {}
    for start in range(min(size, limit)):
        pick = rng.randrange(start, size)
        value = swaps.get(pick, pick)
        if pick != start:
            swaps[pick] = swaps.get(start, start)
        swaps.pop(start, None)
        yield value


def _result(spec, index, limits):
    return dict(schema=SEARCH_SCHEMA, spec=spec.to_dict(), requested_index=index, status="no_incumbent",
                reason=None, size=None, count=None, bound=None, proof=None, limits=asdict(limits),
                production_steps=0, trials=[], **dict.fromkeys(SUMMARY))


def _assess(domain, index, bound, limits, result):
    """Return a fully checked improvement or leave the previous proof intact."""
    remaining = limits.max_total_steps - result["production_steps"]
    allowance = min(remaining, limits.portfolio.max_steps)
    lift = domain.select(index)
    portfolio = certify_cyclic_portfolio(lift, limits=replace(limits.portfolio, max_steps=allowance))
    result["production_steps"] += portfolio["steps"]
    attempt = dict(index=index, steps=portfolio["steps"], allowance=allowance, status=portfolio["status"],
                   lower_bound=portfolio["lower_bound"], upper_bound=portfolio["upper_bound"],
                   k=portfolio["k"], reason=portfolio["reason"], choice_chart_steps=0, admission=None)
    result["trials"].append(attempt)
    if portfolio["status"] not in ("bounded", "exact"):
        return
    # An unverified proposal may prompt an inspection but cannot replace a proved incumbent.
    priority = (portfolio["lower_bound"], portfolio["k"])
    if result["proof"] is not None and priority <= (result["lower_bound"], result["k"]):
        return
    choice = certify_cyclic_choice(domain, index)
    attempt["choice_chart_steps"] = choice["chart_steps"]
    if choice["status"] != "certified":
        attempt.update(admission=choice["status"], reason=choice["reason"])
        return
    proof = certify_domain_optimum(domain.spec, choice, bound, portfolio, limits=limits.reader)
    attempt["admission"] = proof["status"]
    if proof["status"] == "budget_exhausted":
        attempt["reason"] = proof["reason"]
        return
    if proof["status"] not in ("optimal", "bounded"):
        raise ArithmeticError("inconsistent internally generated optimum proof: " + str(proof["reason"]))
    result.update(status=proof["status"], proof=proof, **{k: proof[k] for k in SUMMARY})


def optimize_cyclic_domain(spec, *, index=None, limits=DomainSearchLimits()):
    """Bound the maximum d among members with k>0, optionally testing one named index.

    The search is allowed to stop as soon as one member reaches the common
    ceiling. An incomplete search never supplies a stronger domain upper bound.
    """
    if not isinstance(spec, CyclicDivisorSpec) or not isinstance(limits, DomainSearchLimits):
        raise TypeError("expected CyclicDivisorSpec and DomainSearchLimits")
    if index is not None and (type(index) is not int or index < 0):
        raise ValueError("index must be a nonnegative integer")
    result = _result(spec, index, limits)
    try:
        domain = build_cyclic_domain(spec, limits=limits.domain)
        report = domain.summary()
        counted = check_cyclic_count(spec, report, limits=limits.reader.domain)
        if counted["status"] == "budget_exhausted":
            raise WorkLimitExceeded(counted["reason"])
        if counted["status"] != "checked":
            raise ArithmeticError("invalid internally generated count")
        result.update(size=domain.size, count=report)
        if index is not None and index >= domain.size:
            raise ValueError("index outside the cyclic divisor domain")
        if not domain.size:
            return {**result, "status": "empty", "reason": "no support pairs meet the specification"}
        bound = certify_divisor_bound(spec, limits=limits.bound)
        result["bound"] = bound
        if bound["status"] != "bounded":
            return {**result, "status": bound["status"], "reason": bound["reason"]}
        checked = check_divisor_bound(spec, bound, limits=limits.reader.bound)
        if checked["status"] == "budget_exhausted":
            raise WorkLimitExceeded(checked["reason"])
        if checked["status"] != "checked":
            raise ArithmeticError("invalid internally generated domain bound")

        stream = _indices(domain.size, limits.max_trials, limits.seed) if index is None else (index,)
        for candidate in stream:
            if (len(result["trials"]) >= limits.max_trials or not limits.portfolio.max_steps
                    or result["production_steps"] >= limits.max_total_steps):
                break
            _assess(domain, candidate, bound, limits, result)
            if result["status"] == "optimal":
                return result
        if result["proof"] is not None:
            result["reason"] = "the best checked member has not reached the common ceiling"
        elif not result["trials"] or any("budget_exhausted" in (t["status"], t["admission"])
                                         for t in result["trials"]):
            result.update(status="budget_exhausted", reason="limits prevented a checked positive-dimensional result")
        else:
            result["reason"] = "no positive-dimensional member was certified in the submitted trials"
    except (WorkLimitExceeded, JSONLimitExceeded) as exc:
        if result["proof"] is None:
            result["status"] = "budget_exhausted"
        result["reason"] = str(exc)
    return result
