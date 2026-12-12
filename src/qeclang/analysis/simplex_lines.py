"""Verify a uniform price on every projective line of a simplex-repetition product."""
from qeclang.algebra.binary import nonnegative_integer, set_bits
from qeclang.algebra.tracked import tracked_basis, tracked_reduce
from qeclang.constructions.simplex import simplex_check
from qeclang.constructions.simplex_product import simplex_product_shape, simplex_repetition


class _Work:
    def __init__(self, limit):
        self.limit = nonnegative_integer(limit, "max_work")
        self.used = 0

    def charge(self, units=1):
        if units > self.limit-self.used:
            raise ValueError("simplex line check exceeds max_work")
        self.used += units


def _payload(shape, lines):
    n, r, sites = shape["n"], shape["seed_rows"], shape["n_qubits"]
    seed = n*r + r*(n+r+n.bit_length()) + 2*n + r
    sparse = shape["edges"]*sites.bit_length()
    workspace = sites*(lines.bit_length()+3) + shape["x_checks"]
    return seed + sparse + workspace


def _physical_rows(shape, work):
    m, b, sites = shape["m"], shape["length"], shape["n_qubits"]
    mx, mz = shape["x_checks"], shape["z_checks"]
    code = simplex_repetition(m, b, max_sites=sites, max_checks=mx+mz, max_edges=shape["edges"],
                              max_validation_work=shape["validation_work"])
    if code.hx.shape != (mx, sites) or code.hz.shape != (mz, sites):
        raise ValueError("unexpected simplex product dimensions")
    # The VV error selecting j=0 in every label block violates exactly
    # the j=0 copy of each original seed check.
    vv = shape["n"]*b
    target = 0
    for i, row in enumerate(code.hx.rows):
        work.charge(1+len(row))
        odd = sum(site < vv and site % b == 0 for site in row) % 2
        if odd != (i % b == 0):
            raise ValueError("simplex product has a different target syndrome")
        target |= odd << i
    return code.hx.rows, target


def _verify_line(labels, seed, basis, rows, target, length, work, loads, counts):
    line = sum(1 << (label-1) for label in labels)
    coefficients, _ = tracked_reduce(line, basis, work)
    if coefficients is None:
        raise ValueError("projective line is outside the seed row span")
    actual = seed_word = parity = 0
    for i in set_bits(coefficients):
        work.charge()
        seed_word ^= seed.rows[i]
        counts["seed_xors"] += 1
        for j in range(i*length, (i+1)*length):
            row = rows[j]
            work.charge(1+len(row))
            for site in row:
                actual ^= 1 << site
            parity ^= (target >> j) & 1
            counts["physical_xors"] += 1
            counts["incidence_visits"] += len(row)
    if seed_word != line:
        raise ValueError("combination of original seed checks differs from the line")
    block = (1 << length) - 1
    expected = sum(block << ((label-1)*length) for label in labels)
    if actual != expected or parity != 1:
        raise ValueError("physical line support or syndrome differs from the expected lift")
    work.charge(3*length)
    for site in set_bits(actual):
        loads[site] += 1


def check_simplex_lines(m, length=None, *, max_sites=1_000_000, max_lines=100_000,
                        max_bits=8_000_000, max_work=10_000_000):
    """Check one unit of price per line using the original sparse X checks.

    Each triple of nonzero binary labels with XOR zero appears once in
    increasing order. The returned price divided by capacity gives a lower
    bound on the fractional cover cost of this specific physical syndrome.

    The bit proxy covers the packed seed and tracked basis, sparse product
    incidences, column loads and working masks. Work counts construction
    and validation proxies, label pairs, reduction steps, XORs and incidence
    visits. These bounds exclude object overhead and integer bit complexity.
    """
    shape = simplex_product_shape(m, length, max_sites=max_sites)
    n, r, b, sites = shape["n"], shape["seed_rows"], shape["length"], shape["n_qubits"]
    lines = n*(n-1)//6
    if lines > nonnegative_integer(max_lines, "max_lines"):
        raise ValueError("simplex line count exceeds max_lines")
    bits = _payload(shape, lines)
    if bits > nonnegative_integer(max_bits, "max_bits"):
        raise ValueError("simplex line check exceeds max_bits")
    work = _Work(max_work)
    work.charge(3*r + n*(n-1)//2 + sites)
    work.charge(shape["validation_work"] + shape["x_checks"] + shape["z_checks"] + shape["edges"])
    seed = simplex_check(shape["m"], max_sites=n, max_bits=n*r)
    if seed.shape != (r, n):
        raise ValueError("unexpected simplex seed dimensions")
    basis = tracked_basis(seed.rows, work)
    if len(basis) != r:
        raise ValueError("simplex seed checks are dependent")
    rows, target = _physical_rows(shape, work)
    loads = [0]*sites
    counts = dict(seed_xors=0, physical_xors=0, incidence_visits=0)
    seen = 0
    for u in range(1, n+1):
        for v in range(u+1, n+1):
            w = u ^ v
            if v < w:
                _verify_line((u, v, w), seed, basis, rows, target, b, work, loads, counts)
                seen += 1
    capacity = (n-1)//2
    if seen != lines or any(load != (capacity if i < n*b else 0) for i, load in enumerate(loads)):
        raise ValueError("projective lines failed to realize the uniform column loads")
    return dict(schema="qeclang.simplex_lines.v1", status="checked", **shape, lines=seen,
                seed_rank=len(basis), line_weight=3*b, vv_load=capacity, cc_load=0,
                capacity=capacity, total_price=seen, work=work.used, payload_bits=bits, **counts)


__all__ = ["check_simplex_lines"]
