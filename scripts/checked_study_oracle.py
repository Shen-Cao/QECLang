"""Bounded independent finite oracles for the checked scalar-cyclic study campaign."""
from itertools import combinations
from math import gcd


def representative_supports(construction):
    order, = construction["orders"]
    if type(order) is not int or not 1 <= order <= 13:
        raise ValueError("oracle requires a cyclic order of at most 13")
    supports = []
    for side in ("a", "b"):
        matrix = construction[side]
        if matrix["shape"] != [1, 1]:
            raise ValueError("oracle requires scalar seeds")
        terms = matrix["entries"][0][0]
        if any(len(term) != 1 or type(term[0]) is not int or not 0 <= term[0] < order for term in terms):
            raise ValueError("invalid cyclic exponents")
        support = [term[0] for term in terms]
        if support != sorted(set(support)) or len(support) > 2:
            raise ValueError("oracle requires canonical support of at most two terms")
        supports.append(support)
    return order, supports


def affine_minimum(order, supports):
    """Enumerate all units and both independent sets of translations literally."""
    best = None
    for u in range(order):
        if gcd(u, order) != 1:
            continue
        images = [min(sorted((u * i + shift) % order for i in support) for shift in range(order))
                  for support in supports]
        if best is None or images < best:
            best = images
    return best


def finite_distance(construction, *, through=5, max_candidates=100_000):
    """Build literal rows, close their spans and inspect physical supports by weight."""
    order, (a, b) = representative_supports(construction)
    if (type(through) is not int or not 0 <= through <= 5
            or type(max_candidates) is not int or not 0 <= max_candidates <= 100_000):
        raise ValueError("oracle limits exceed the fixed five-layer or candidate cap")
    n = 2 * order

    def check_rows(left, right):
        return [sum(1 << ((r + t) % order) for t in left)
                | sum(1 << (order + (r - t) % order) for t in right) for r in range(order)]

    hx, hz = check_rows(a, b), check_rows(b, a)
    if any((x & z).bit_count() % 2 for x in hx for z in hz):
        raise ValueError("literal oracle CSS rows fail commutation")
    spans, rank, closure_work = {}, {}, 0
    for sector, rows in (("x", hx), ("z", hz)):
        span = {0}
        for row in rows:
            closure_work += len(span)
            span |= {word ^ row for word in span}
        spans[sector] = span
        rank[sector] = len(span).bit_length() - 1
    k = n - sum(rank.values())
    result = {"n": n, "k": k, "rank": rank, "span_xors": closure_work,
              "max_check_weight": max(row.bit_count() for row in hx + hz),
              "max_qubit_degree": max(sum((row >> i) & 1 for row in hx + hz) for i in range(n)),
              "through": through, "candidate_cap_per_sector": max_candidates, "sectors": {}}
    for sector, checks in (("x", hz), ("z", hx)):
        examined = 0
        lower = 1
        witness = None
        status = "no_logicals" if k == 0 else "weight_limit"
        if k:
            for weight in range(1, min(n, through) + 1):
                for support in combinations(range(n), weight):
                    if examined == max_candidates:
                        status = "candidate_limit"
                        break
                    word = sum(1 << site for site in support)
                    examined += 1
                    if word not in spans[sector] and all((word & row).bit_count() % 2 == 0 for row in checks):
                        witness, status = word, "exact"
                        break
                if status in ("candidate_limit", "exact"):
                    break
                lower = weight + 1
        result["sectors"][sector] = {"status": status, "lower": lower if k else None,
                                     "upper": None if witness is None else witness.bit_count(),
                                     "witness": None if witness is None else hex(witness), "candidates": examined}
    sectors = result["sectors"].values()
    result["pauli"] = None if k == 0 else {
        "lower": min(s["lower"] for s in sectors),
        "upper": min((s["upper"] for s in sectors if s["upper"] is not None), default=None)}
    return result


def check_score(score, oracle):
    if score.get("k") is not None and score["k"] != oracle["k"]:
        raise ValueError("score dimension differs from explicit row-space cardinalities")
    if score["status"] != "scored":
        if (score["objective"] is not None or score.get("pauli") is not None
                or (score["status"] == "no_logicals" and oracle["k"] != 0)):
            raise ValueError("unscored representative has an inconsistent distance claim")
        return "no_logicals" if score["status"] == "no_logicals" else "unscored"
    bounds = score["pauli"]
    expected = [oracle["k"], bounds["lower_bound"], -oracle["max_check_weight"], -oracle["max_qubit_degree"]]
    if not oracle["k"] or expected != score["objective"]:
        raise ValueError("score differs from literal dimension, locality or its checked lower bound")
    lower, upper = oracle["pauli"]["lower"], oracle["pauli"]["upper"]
    if lower > bounds["upper_bound"] or (upper is not None and upper < bounds["lower_bound"]):
        raise ValueError("checked Pauli interval contradicts independent support enumeration")
    return "exact_oracle" if upper == lower else "oracle_incomplete"
