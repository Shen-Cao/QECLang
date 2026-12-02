"""Literal subgroup traversal and binary CSS support search for finite product groups."""
from collections import deque
from itertools import combinations, product
from math import gcd, lcm, prod


def add(a, b, orders, sign=1):
    return tuple((x + sign*y) % m for x, y, m in zip(a, b, orders, strict=True))


def subgroup(orders, p, q):
    """Traverse the Cayley graph from the identity with all four directed steps."""
    zero = (0,) * len(orders)
    seen, todo = {zero}, deque([zero])
    while todo:
        x = todo.popleft()
        for step in (p, q):
            for sign in (-1, 1):
                y = add(x, step, orders, sign)
                if y not in seen:
                    seen.add(y)
                    todo.append(y)
    projections = [len({x[i] for x in seen}) for i in range(len(orders))]
    cyclic_sizes = [lcm(*(m//gcd(m, v) for m, v in zip(orders, s))) for s in (p, q)]
    return {"subgroup_size": len(seen), "components": prod(orders)//len(seen), "neighbors": 4*len(seen),
            "coordinate_projection_sizes": projections, "cyclic_orders_of_steps": cyclic_sizes}


def literal_rows(orders, a, b):
    if prod(orders) > 24:
        raise ValueError("physical product-group oracle permits at most 24 group sites")
    group = list(product(*(range(m) for m in orders)))
    labels = {site: i for i, site in enumerate(group)}

    def rows(left, right):
        return tuple(sum(1 << labels[add(r, t, orders)] for t in left)
                     | sum(1 << (len(group) + labels[add(r, t, orders, -1)]) for t in right) for r in group)

    return rows(a, b), rows(b, a)


def remainder(word, pivots):
    while word:
        greatest = word.bit_length() - 1
        if greatest not in pivots:
            break
        word ^= pivots[greatest]
    return word


def row_basis(rows):
    pivots = {}
    for row in rows:
        r = remainder(row, pivots)
        if r:
            pivots[r.bit_length()-1] = r
    return pivots


def sector(rows, opposite, width, through, limit):
    span, constraints = row_basis(rows), row_basis(opposite)
    witnesses = []
    for site in range(width):
        if site in constraints:
            continue
        word = 1 << site
        for j in sorted(constraints):
            if (word & constraints[j]).bit_count() % 2:
                word |= 1 << j
        if remainder(word, span):
            witnesses.append(word)
    if not witnesses:
        raise ValueError("literal product code unexpectedly lacks a physical logical")
    upper = min(witnesses, key=lambda w: (w.bit_count(), w))
    if any((upper & r).bit_count() % 2 for r in opposite):
        raise ArithmeticError("kernel-derived upper witness has a syndrome")
    columns = [sum(((r >> j) & 1) << i for i, r in enumerate(opposite)) for j in range(width)]
    count, lower, status = 0, 1, "weight_limit"
    for weight in range(1, min(through, upper.bit_count())+1):
        for support in combinations(range(width), weight):
            if count == limit:
                status = "candidate_limit"
                break
            count += 1
            syndrome = 0
            for j in support:
                syndrome ^= columns[j]
            if not syndrome:
                word = sum(1 << j for j in support)
                if remainder(word, span):
                    upper, status = word, "exact"
                    break
        if status != "weight_limit":
            break
        lower = weight + 1
    if lower == upper.bit_count():
        status = "exact"
    return {"rank": len(span), "lower": lower, "upper": upper.bit_count(), "witness": hex(upper),
            "candidates": count, "status": status}


def physical_reference(orders, a, b, checks, *, max_candidates=750_000):
    if type(max_candidates) is not int or not 0 <= max_candidates <= 750_000:
        raise ValueError("physical oracle candidate cap out of range")
    hx, hz = checks
    if any((x & z).bit_count() % 2 for x in hx for z in hz):
        raise ValueError("literal noncommuting CSS rows")
    p, q = add(a[1], a[0], orders, -1), add(b[1], b[0], orders, -1)
    orbit = subgroup(orders, p, q)
    n = 2*prod(orders)
    through = n if n <= 18 else 6
    sectors = {s: sector(same, opposite, n, through, max_candidates)
               for s, same, opposite in (("x", hx, hz), ("z", hz, hx))}
    return {**orbit, "n": n, "k": n-sum(r["rank"] for r in sectors.values()),
            "sectors": sectors, "weight_limit": through, "per_sector_candidate_limit": max_candidates}
