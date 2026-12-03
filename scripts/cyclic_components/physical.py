"""Literal original-site checks and map oracles for normalized cyclic copies."""
from abelian_binomial_oracle import row_basis, sector
from benchmark_binomial_distance import require
from cyclic_quotient.physical_oracle import literal_rows


def sparse_row(order, a, b, kind, index):
    left, right = (a, b) if kind == "x_check" else (b, a)
    return sorted((index+i) % order for i in left) + sorted(order+(index-i) % order for i in right)


def components_by_traversal(order, a, b):
    if order > 450:
        raise ValueError("complete orbit traversal exceeds the finite physical cohort")
    moves = {i-j for terms in (a, b) for i in terms for j in terms}
    seen, todo = {0}, [0]
    while todo:
        v = todo.pop()
        for step in moves:
            target = (v+step) % order
            if target not in seen:
                seen.add(target)
                todo.append(target)
    return order//len(seen)


def exact_small(code):
    """Inspect every X and Z word, using literal check rows and explicit stabilizer spans."""
    if code.n > 10:
        raise ValueError("whole physical word census is limited to ten sites")
    result = {}
    for side, own, opposite in (("x", code.hx, code.hz), ("z", code.hz, code.hx)):
        span = {0}
        for row in own.rows:
            span |= {word ^ row for word in span}
        logical = [w for w in range(1 << code.n) if w not in span and all(
            (w & r).bit_count() % 2 == 0 for r in opposite.rows)]
        best = min(logical, key=lambda w: (w.bit_count(), w), default=None)
        d = best.bit_count() if best is not None else None
        result[side] = {"lower": d, "upper": d, "rank": len(span).bit_length()-1,
                        "witness": None if best is None else hex(best), "words": 1 << code.n}
    return result


def finite_oracle(code):
    if code.n <= 10:
        return exact_small(code)
    if code.k == 0:
        return {s: {"rank": len(row_basis(m.rows)), "lower": None, "upper": None}
                for s, m in (("x", code.hx), ("z", code.hz))}
    # Whole supports through three, with independent constructive kernel uppers if a layer stops.
    return {s: sector(own.rows, other.rows, code.n, 3, 250_000)
            for s, own, other in (("x", code.hx, code.hz), ("z", code.hz, code.hx))}


def label_formula(rel, copy, local, kind):
    block, i = divmod(local, rel.child_order)
    offsets = {"qubit": (rel.origin_a, -rel.origin_b), "x_check": (0,), "z_check": (rel.origin_a-rel.origin_b,)}
    return block*rel.parent_order + (copy+offsets[kind][block]+rel.copies*i) % rel.parent_order


def check_rows(rel, a, b, *, full):
    """Verify all finite rows, or sparse endpoint rows of first/middle/last enormous copies."""
    L, T = rel.parent_order, rel.child_order
    components = range(rel.copies) if full else sorted({0, rel.copies//2, rel.copies-1})
    local_rows = range(T) if full else sorted({0, T//2, T-1})
    sets = {"x_check": set(), "z_check": set(), "qubit": set()}
    rows, incidences, round_trips = 0, 0, 0
    for c in components:
        for kind in sets:
            count = T*(2 if kind == "qubit" else 1)
            indices = range(count) if full else sorted({0, count//2, count-1})
            for i in indices:
                j = rel.embed_label(c, i, kind=kind)
                require(j == label_formula(rel, c, i, kind) and rel.project_label(j, kind=kind) == (c, i),
                        "label embedding or reverse projection differs")
                require(j not in sets[kind], "distinct labels collided in the parent")
                sets[kind].add(j)
                round_trips += 1
        for kind in ("x_check", "z_check"):
            for index in local_rows:
                dest = rel.embed_label(c, index, kind=kind)
                child_row = sparse_row(T, rel.a_support, rel.b_support, kind, index)
                original = sparse_row(L, a, b, kind, dest)
                require(rel.embed(c, child_row) == original, "mapped raw row differs from literal parent support")
                require(sorted(rel.project(original)) == [(c, i) for i in child_row],
                        "projected parent generator differs from the child's physical row")
                rows += 1
                incidences += len(original)
    if full:
        require(all(sets[k] == set(range((2 if k == "qubit" else 1)*L)) for k in sets),
                "finite maps missed a parent label")
    return {"individually_checked_labels": round_trips, "checked_generator_rows": rows, "checked_incidences": incidences,
            "scope": "all_copies_all_labels" if full else "sampled_copies_and_labels"}


def finite(lift, rel, a, b):
    parent = lift.lower(max_sites=900, max_bits=1_100_000, max_blocks=4)
    child = rel.child.lower(max_sites=900, max_bits=1_100_000, max_blocks=4)
    require((parent.hx.rows, parent.hz.rows) == literal_rows(rel.parent_order, a, b)
            and (child.hx.rows, child.hz.rows) == literal_rows(rel.child_order, rel.a_support, rel.b_support),
            "native matrices differ from literal physical coordinates")
    copies = components_by_traversal(rel.parent_order, a, b)
    origins = min(a, default=0), min(b, default=0)
    require(copies == rel.copies and (rel.origin_a, rel.origin_b) == origins,
            "relative step traversal or canonical origin differs")
    for original, origin, local in zip((a, b), origins, (rel.a_support, rel.b_support), strict=True):
        require(tuple(origin+copies*j for j in local) == tuple(original),
                "normalized support does not reconstruct the submitted exponents")
    before, after = finite_oracle(parent), finite_oracle(child)
    require(parent.k == rel.copies*child.k and
            all(before[s]["rank"] == rel.copies*after[s]["rank"] for s in ("x", "z")),
            "full binary ranks disagree with direct-sum multiplication")
    for s in ("x", "z"):
        if parent.k:
            require(max(before[s]["lower"], after[s]["lower"]) <= min(before[s]["upper"], after[s]["upper"]),
                    "finite physical intervals contradict the disjoint-copy identity")
    return {"parent_k": parent.k, "child_k": child.k, "parent": before, "child": after}
