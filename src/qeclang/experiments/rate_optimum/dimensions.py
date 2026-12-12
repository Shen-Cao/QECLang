"""Separate the exact-k intervals and count maximizing positions when disjoint."""
from qeclang.algebra.polynomial import poly_mod
from qeclang.analysis.cyclic_quotient.physical import require
from ..domain_coverage.model import SCHEMA as COVERAGE
from ..rate_screen.model import class_ceilings


def _by_dimension(spec, classes, evidence, budget):
    # Every included class is populated. Two nonempty seed patterns detect all singletons.
    floor = 2 if spec.weight_a and spec.weight_b else 1
    strata = {}
    for row, upper in classes:
        k = row["k"]
        entry = strata.setdefault(k, dict(k=k, anchored=0, total=0, lower_bound=floor,
                                         upper_bound=0, maximum=None))
        entry["anchored"] += row["anchored"]
        entry["total"] += row["total"]
        entry["upper_bound"] = max(entry["upper_bound"], upper)

    for proof in evidence:
        if proof["schema"] == COVERAGE:
            members = (a["receipt"] for a in proof["assessments"])
        else:
            members = (proof,)
        for member in members:
            budget.charge()
            if member is None or not member["k"]:
                continue
            require(member["k"] in strata, "member has no eligible logical dimension in the census")
            entry = strata[member["k"]]
            entry["lower_bound"] = max(entry["lower_bound"], member["lower_bound"])
    for row in strata.values():
        lo, hi = row["lower_bound"], row["upper_bound"]
        require(lo <= hi, "contradictory distance bounds at a fixed dimension")
        row["maximum"] = lo if lo == hi else None
    return [strata[k] for k in sorted(strata)]


def _attaining(spec, census, groups, evidence, rows, classes, maximum, budget):
    """Count a disjoint cover of all exact gcd classes still capable of attaining maximum.

    Overlaps are harmless only when their common ceiling is strictly lower.
    If unique coverage cannot be established, withhold the count, not the maximum.
    """
    if maximum is None:
        return None, None
    divisors, anchored = [], 0
    for group, row in zip(groups, rows, strict=True):
        if row["upper_bound"] < maximum or row["evidence_index"] is None:
            continue
        proof = evidence[row["evidence_index"]]
        if proof["schema"] != COVERAGE or proof["bounded_members"] or proof["unassessed_members"]:
            continue
        for i, _, _ in group["maps"]:
            divisors.append(int(census["domains"][i]["divisor"], 16))
            anchored += proof["histogram"].get(str(maximum), 0)
    for entry, upper in classes:
        if upper < maximum:
            continue
        budget.charge(len(divisors))
        g = int(entry["gcd"], 16)
        if sum(not poly_mod(g, d, budget=budget) for d in divisors) != 1:
            return None, None
    numerator, denominator = anchored, 1
    for w in (spec.weight_a, spec.weight_b):
        if w:
            numerator *= spec.order
            denominator *= w
    total, rem = divmod(numerator, denominator)
    require(anchored > 0 and not rem, "maximizer count contradicts existence or translation symmetry")
    return anchored, total


def dimension_facts(spec, census, groups, evidence, rows, maximum, budget):
    classes = list(class_ceilings(spec, census, groups, budget))
    dimensions = _by_dimension(spec, classes, evidence, budget)
    anchored, total = _attaining(spec, census, groups, evidence, rows, classes, maximum, budget)
    return dict(dimension_bounds=dimensions, attaining_anchored_pairs=anchored, attaining_pairs=total)
