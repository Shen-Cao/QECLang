"""Check both candidate placements on literal CSS rows and small binary spans."""
from itertools import combinations

from benchmark_binomial_distance import require
from cyclic_quotient.physical_oracle import eliminate, pack, paper_rows, xor_basis


def _span(rows):
    result = {0}
    for row in rows:
        result |= {v ^ row for v in result}
    return result


def _closed(word, rows):
    return all((word & row).bit_count() % 2 == 0 for row in rows)


def _minimum(span, opposite, n):
    for weight in range(1, n+1):
        for sites in combinations(range(n), weight):
            word = sum(1 << i for i in sites)
            if word not in span and _closed(word, opposite):
                return weight
    raise ArithmeticError("no logical in a positive-dimensional sector")


def physical(lift, left, right, word):
    """Report the unconditioned code dimension and any conditional distance evidence."""
    order = lift.n//2
    code = lift.lower(max_sites=1024, max_bits=1_400_000, max_blocks=4)
    hx, hz = paper_rows(order, left, right)
    require((code.hx.rows, code.hz.rows) == (hx, hz), "first-column and native ordered rows disagree")
    small = order <= 6
    if small:
        x, z = _span(hx), _span(hz)
        rx, rz = len(x).bit_length()-1, len(z).bit_length()-1
        stabilizer = z.__contains__
    else:
        basis = xor_basis(hz)
        rx, rz = len(xor_basis(hx)), len(basis)

        def stabilizer(v):
            return eliminate(basis, v)[0] == 0

    require((rx, rz) == (code.hx.rank(), code.hz.rank()), "binary ranks disagree with physical spans")
    k = code.n-rx-rz
    result = {"k": k, "rank_x": rx, "rank_z": rz, "distance": None, "placements": None}
    if k and small:
        dx = _minimum(x, hz, code.n)
        dz = _minimum(z, hx, code.n)
        require(dx == dz, "sector minima differ")
        result["distance"] = min(dx, dz)
    if k and word is not None:
        def classify(v):
            if not _closed(v, hx):
                return "detectable"
            return "stabilizer" if stabilizer(v) else "logical"

        result["placements"] = [classify(word), classify(word << order)]
        require("logical" in result["placements"], "neither physical placement is a logical")
        if left and right:
            require("detectable" not in result["placements"], "annihilator left a nonzero syndrome")
        if small:
            require(result["distance"] <= word.bit_count(), "bound below exact distance")
    return result


def verify_materialized(logical, left, right, order, word, facts):
    operator = pack(logical["operator"], 2*order)
    dual = pack(logical["dual"], 2*order)
    hx, hz = paper_rows(order, left, right)
    require(operator in (word, word << order) and facts["placements"][int(operator != word)] == "logical",
            "translated witness differs from the logical placement")
    require(_closed(operator, hx) and _closed(dual, hz) and (operator & dual).bit_count() % 2 == 1,
            "physical logical and dual pairing failed")
