"""Sparse hypergraph products of simplex checks and an open repetition chain."""
from qeclang.algebra import SparseBinaryMatrix
from qeclang.algebra.binary import nonnegative_integer
from qeclang.codes import SparseCSSCode
from .simplex import simplex_supports


def simplex_product_shape(m, length=None, *, max_sites=1_000_000):
    """Compute physical dimensions and exact incidence costs without constructing rows.

    The simplex seed has n = 2**m - 1 columns and n - m rows. The open
    repetition chain defaults to length 2**(m-1). max_sites bounds the
    combined number of VV and CC qubits.
    """
    m = nonnegative_integer(m, "m")
    if m < 2:
        raise ValueError("simplex dimension m must be at least two")
    if length is not None:
        length = nonnegative_integer(length, "length")
        if length < 2:
            raise ValueError("repetition length must be at least two")
    maximum = nonnegative_integer(max_sites, "max_sites")
    # VV alone requires at least 2**m sites and, at the default length,
    # at least 2**(2*m-2). Compare bit lengths before shifting.
    if m >= maximum.bit_length() or (length is None and 2*m-2 >= maximum.bit_length()):
        raise ValueError("simplex product exceeds max_sites")
    n = (1 << m) - 1
    r = n - m
    if length is None:
        length = (n + 1) // 2
    if length > (maximum + r) // (n + r):
        raise ValueError("simplex product exceeds max_sites")
    t = length - 1
    sites = n*length + r*t
    mx, mz = r*length, n*t
    edges = 3*r*length + 2*r*t + 2*n*t + 3*r*t
    # In VV the mixed incidence count factors as nnz(A)*nnz(B) = 6*r*t.
    # Each of the r*t CC sites has X degree two and Z degree three.
    work = mx + mz + edges + 12*r*t
    return dict(m=m, length=length, n=n, seed_rows=r, n_qubits=sites,
                x_checks=mx, z_checks=mz, edges=edges, validation_work=work)


def _x_rows(seed, n, length):
    for check, support in enumerate(seed):
        start = n*length + check*(length-1)
        for j in range(length):
            row = [i*length + j for i in support]
            if j:
                row.append(start + j - 1)
            if j < length - 1:
                row.append(start + j)
            yield row


def _z_rows(seed, n, length):
    # Transpose only the simplex seed, storing the offset of each CC block.
    offsets = [[] for _ in range(n)]
    for check, support in enumerate(seed):
        start = n*length + check*(length-1)
        for i in support:
            offsets[i].append(start)
    for i, starts in enumerate(offsets):
        for j in range(length-1):
            left = i*length + j
            yield (left, left + 1, *(start + j for start in starts))


def simplex_repetition(m, length=None, *, max_sites=1_000_000, max_checks=1_000_000,
                       max_edges=10_000_000, max_validation_work=10_000_000) -> SparseCSSCode:
    """Build the ordered VV/CC checks directly as sparse support rows.

    Check and incidence limits apply to both sectors combined. Validation
    includes row visits, incidence visits and shared-site X/Z check pairs.
    All three counts are admitted before the seed or product is allocated.
    """
    shape = simplex_product_shape(m, length, max_sites=max_sites)
    for name, limit, need in (
        ("max_checks", max_checks, shape["x_checks"] + shape["z_checks"]),
        ("max_edges", max_edges, shape["edges"]),
        ("max_validation_work", max_validation_work, shape["validation_work"]),
    ):
        if need > nonnegative_integer(limit, name):
            raise ValueError(f"simplex product exceeds {name}")
    n, length, sites = shape["n"], shape["length"], shape["n_qubits"]
    seed = simplex_supports(shape["m"], max_sites=n)
    hx = SparseBinaryMatrix.from_supports(_x_rows(seed, n, length), sites)
    hz = SparseBinaryMatrix.from_supports(_z_rows(seed, n, length), sites)
    return SparseCSSCode(hx, hz, name="hypergraph product", max_validation_work=max_validation_work)


__all__ = ["simplex_product_shape", "simplex_repetition"]
