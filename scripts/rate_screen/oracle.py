"""Exact member checks and class-by-class unions for the cyclic rate screen."""
from collections import Counter
from itertools import product
from math import gcd

from benchmark_binomial_distance import require
from cyclic_domain.oracle import remainder
from cyclic_quotient.physical_oracle import sites
from cyclic_rate.oracle import _row_generator, _supports, _gcd
from divisor_bound.physical import physical
from qeclang.experiments.study import _candidate


def unit_image(order, d, u):
    """Find the image ideal by taking the lowest-degree row of its cyclic span."""
    word = 0
    for j in sites(d):
        word ^= 1 << (u*j % order)
    return _row_generator(word, order, (1 << order)-1) if word else (1 << order) | 1


def check_maps(spec, result):
    n = spec.order
    domains = result["census"]["domains"]
    labels = [int(d["divisor"], 16) for d in domains]
    ceilings = {}
    for group in result["groups"]:
        d = int(group["representative"]["divisor"], 16)
        orbit = {unit_image(n, d, u) for u in range(n) if gcd(u, n) == 1}
        require(d == min(orbit), "unit representative differs from the least image")
        observed = set()
        for index, unit, inverse in group["maps"]:
            target = labels[index]
            require(target not in ceilings and unit*inverse % n == 1 % n, "duplicate image or invalid inverse")
            require(unit_image(n, d, unit) == target and unit_image(n, target, inverse) == d,
                    "ordered row spans disagree with forward or inverse substitution")
            ceilings[target] = group["upper_bound"]
            observed.add(target)
        require(observed == orbit, "domain maps do not cover the physical unit orbit")
    require(set(labels) == set(ceilings), "some minimal divisors have no image")
    return ceilings


def count_union(spec, result, pairs):
    """A stratum in multiple domains gets the strongest of their ceilings, once."""
    ceilings = check_maps(spec, result)
    threshold = max(1, spec.min_k)
    scope = {}
    for key, classes in zip(("pairs", "anchored_pairs"), pairs, strict=True):
        statistics = Counter()
        active = {}
        for g, count in classes.items():
            if 2*(g.bit_length()-1) < threshold:
                continue
            bounds = [value for d, value in ceilings.items() if not remainder(g, d)]
            require(bounds, "eligible common gcd absent from all minimal domains")
            active[g] = min(bounds)
            statistics["positive"] += count
            if len(bounds) > 1:
                statistics["overlap"] += count
            if active[g] >= result["target"]:
                statistics["remaining"] += count
            elif max(bounds) >= result["target"]:
                statistics["eliminated_by_overlap"] += count
        require(statistics["positive"] == result["positive_"+key] and
                statistics["remaining"] == result["remaining_"+key], "weighted exact-class union differs")
        upper = max(active.values(), default=None)
        verdict = "empty" if upper is None else "unresolved" if statistics["remaining"] else "ruled_out"
        require(upper == result["upper_bound"] and verdict == result["verdict"], "overall ceiling or verdict differs")
        scope[key] = statistics
    return scope, ceilings


def finite(spec, result):
    """Test every order-limited physical pair, including each applicable local ceiling."""
    n = spec.order
    require(n <= 5, "physical screen oracle is limited to ten sites")
    total, anchored, distances = Counter(), Counter(), []
    for (s, a, x), (t, b, y) in product(_supports(n, spec.weight_a), _supports(n, spec.weight_b)):
        lift = _candidate(tuple(sorted(-i % n for i in s)), t, n)
        ref = physical(lift, s, t, None)
        g = _gcd(a, b)
        require(ref["k"] == 2*(g.bit_length()-1), "native dimension differs from common divisor")
        total[g] += 1
        if x and y:
            anchored[g] += 1
        if ref["k"] >= max(1, spec.min_k):
            distances.append((g, ref["distance"]))
    counts, ceilings = count_union(spec, result, (total, anchored))
    for g, d in distances:
        require(all(d <= cap for divisor, cap in ceilings.items() if not remainder(g, divisor)),
                "an exact physical distance violates its domain ceiling")
    return {"counts": counts, "physical_pairs": sum(total.values()),
            "eligible_distances": Counter(str(d) for _, d in distances),
            "attain_target": sum(d >= result["target"] for _, d in distances)}
