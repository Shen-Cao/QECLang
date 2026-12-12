"""Transport independently checked facts through distinct covered indices."""
from collections import Counter

from qeclang.algebra.polynomial import WorkLimitExceeded
from qeclang.analysis.cyclic_quotient.physical import require
from qeclang.analysis.divisor_bound import check_divisor_bound
from qeclang.constructions import records
from qeclang.constructions.cyclic_cover import check_cyclic_cover
from ..cyclic_portfolio import check_cyclic_portfolio
from ..refinement_evidence import remaining_inspection


def admit_cover(spec, cover, limits, usage):
    result = check_cyclic_cover(spec, cover, limits=limits.cover)
    usage["cover"] = result["usage"]
    if result["status"] == "budget_exhausted":
        raise WorkLimitExceeded(result["reason"])
    require(result["status"] == "checked", result["reason"] or "unverified affine cover")
    return result


def upper_limit(spec, bound, limits, usage):
    if bound is None:
        return 2*spec.order
    result = check_divisor_bound(spec, bound, limits=limits.bound)
    usage["bound_steps"] = result["steps"]
    if result["status"] == "budget_exhausted":
        raise WorkLimitExceeded(result["reason"])
    require(result["status"] == "checked", result["reason"] or "unverified common ceiling")
    return result["upper_bound"]


def representative(spec, group):
    """Reconstruct only after the original supports were independently admitted."""
    cap = records.ConstructionLimits(max_factors=1, max_order=spec.order, max_group_size=spec.order,
                                     max_sites=2*spec.order, max_rows=1, max_columns=1, max_entries=2,
                                     max_terms=spec.weight_a + spec.weight_b, max_exponent=spec.order)
    return records.from_dict(group["construction"], limits=cap)


def inspect_assessment(lift, receipt, limits, usage):
    policy = remaining_inspection(limits.inspection, usage)
    result = check_cyclic_portfolio(lift, receipt, limits=policy, program_limits=limits.program)
    for resource, cost in (result["reader_usage"] or {}).items():
        usage["workflow"][resource] = usage["workflow"].get(resource, 0) + cost
    if result["status"] == "budget_exhausted":
        raise WorkLimitExceeded(result["reason"])
    require(result["status"] == "checked", result["reason"] or "missing representative proof")
    return result


def aggregate(coverage, ceiling, verified):
    """Each verified score describes one disjoint set of original indexed pairs."""
    exact, bounded, zero, assessed = 0, 0, 0, 0
    best = best_index = best_source = largest = None
    distances = Counter()
    for group, review in verified:
        count = len(group["maps"])
        assessed += count
        if not review["k"]:
            zero += count
            continue
        lo = review["lower_bound"]
        hi = min(ceiling, review["upper_bound"])
        require(lo <= hi, "verified member and domain ceiling are inconsistent")
        if lo == hi:
            exact += count
            distances[lo] += count
        else:
            bounded += count
        index = group["maps"][0][0]
        if best is None or lo > best:
            best, best_index, best_source = lo, index, review["source"]
        largest = hi if largest is None else max(largest, hi)

    missing = coverage["size"] - assessed
    if missing:
        largest = ceiling if best is not None else None
    if not coverage["size"]:
        status = "empty"
    elif not missing and zero == coverage["size"]:
        status = "no_logicals"
    elif best is None:
        status = "incomplete"
    else:
        status = "optimal" if largest == best else "bounded"
    return dict(status=status, size=coverage["size"], covered=coverage["covered"],
                complete=coverage["complete"], group_count=coverage["group_count"],
                evaluated_groups=len(verified), exact_members=exact, bounded_members=bounded,
                zero_members=zero, unassessed_members=missing,
                histogram={str(w): distances[w] for w in sorted(distances)},
                lower_bound=best, upper_bound=largest, maximum=best if status == "optimal" else None,
                best_index=best_index, best_source=best_source)
