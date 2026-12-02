"""Finite cosets, physical endpoints and conjugate minimization on literal CSS rows."""
from collections import deque
from itertools import product
from math import prod

from abelian_binomial_oracle import add


def physical_group(orders, a, b):
    if prod(orders) > 102:
        raise ValueError("physical logical oracle admits at most 102 group sites")
    group = tuple(product(*(range(m) for m in orders)))
    labels = {point: i for i, point in enumerate(group)}
    a0, a1 = sorted(a)
    b0, b1 = sorted(b)
    p, q = add(a1, a0, orders, -1), add(b1, b0, orders, -1)

    def rows(left, right):
        return tuple(sum(1 << labels[add(r, j, orders)] for j in left)
                     | sum(1 << (len(group)+labels[add(r, j, orders, -1)]) for j in right) for r in group)

    hx, hz = rows(a, b), rows(b, a)
    which, anchors = {}, []
    for start in group:
        if start in which:
            continue
        component = len(anchors)
        anchors.append(start)
        queue = deque([start])
        which[start] = component
        while queue:
            v = queue.popleft()
            for step in (p, q):
                for sign in (1, -1):
                    w = add(v, step, orders, sign)
                    if w not in which:
                        which[w] = component
                        queue.append(w)
    h = [point for point, c in which.items() if c == 0]
    radix = [m // len({v[i] for v in h if not any(v[:i])}) for i, m in enumerate(orders)]
    if anchors != list(product(*(range(m) for m in radix))):
        raise ArithmeticError("prefix radix box differs from enumerated coset minima")
    naive_errors = sum(tuple(x % s for x, s in zip(point, radix)) != anchors[c] for point, c in which.items())
    return {"orders": orders, "group": group, "labels": labels, "which": which, "anchors": anchors, "radix": radix,
            "naive_vertex_errors": naive_errors, "p": p, "q": q, "face_shift": add(b0, a1, orders, -1),
            "hx": hx, "hz": hz}


def graph(checks):
    """Every physical qubit is an edge between the two literal incident checks."""
    adjacency = [[] for _ in checks]
    endpoints = []
    for site in range(2*len(checks)):
        u, v = (j for j, row in enumerate(checks) if (row >> site) & 1)
        adjacency[u].append((v, site))
        adjacency[v].append((u, site))
        endpoints.append((u, v))
    return adjacency, endpoints


def membership(data, sites, sector, component):
    checks = data["hz"] if sector == "x" else data["hx"]
    _, endpoints = graph(checks)
    incident = {vertex for site in sites for vertex in endpoints[site]}
    adjusted = {add(data["group"][j], data["face_shift"], data["orders"]) if sector == "x"
                else data["group"][j] for j in incident}
    if not adjusted or any(data["which"][point] != component for point in adjusted):
        raise ValueError("physical support leaves its independently traversed component")
    return adjusted


def min_odd_cycle(checks, op):
    """Exact min odd-intersection dual using shortest paths on the binary parity cover."""
    adjacency, _ = graph(checks)
    best = None
    states = 0
    for root in range(len(checks)):
        start, end = (root, 0), (root, 1)
        prev, queue = {start: None}, deque([start])
        while queue and end not in prev:
            src = queue.popleft()
            states += 1
            node, parity = src
            for target, site in adjacency[node]:
                dst = (target, parity ^ ((op >> site) & 1))
                if dst not in prev:
                    prev[dst] = (src, site)
                    queue.append(dst)
        if end not in prev:
            continue
        word, length, cur = 0, 0, end
        while cur != start:
            cur, site = prev[cur]
            word ^= 1 << site
            length += 1
        candidate = length, word
        if best is None or candidate < best:
            best = candidate
    if best is None:
        raise ValueError("no odd-intersection closed walk found")
    weight, word = best
    if weight != word.bit_count() or any((word & row).bit_count() % 2 for row in checks) or (word & op).bit_count() % 2 != 1:
        raise ArithmeticError("shortest closed walk did not yield a physical conjugate of matching weight")
    return {"weight": weight, "witness": hex(word), "roots": len(checks), "states_dequeued": states}


def half_join(checks, op):
    """Exact physical minimum by joining all half-block masks of equal syndrome."""
    n = len(checks)
    if n > 9:
        raise ValueError("complete half-block join is limited to nine group sites")
    tables = []
    for offset in (0, n):
        table = {}
        for half in range(1 << n):
            word = half << offset
            key = (sum(((word & row).bit_count() % 2) << i for i, row in enumerate(checks)), (word & op).bit_count() % 2)
            val = (half.bit_count(), word)
            if key not in table or val < table[key]:
                table[key] = val
        tables.append(table)
    weights = [(w + tables[1][s, 1-p][0], v | tables[1][s, 1-p][1]) for (s, p), (w, v) in tables[0].items()
               if (s, 1-p) in tables[1]]
    weight, word = min(weights)
    return {"weight": weight, "witness": hex(word), "half_masks": 2*(1 << n), "joins": len(weights)}
