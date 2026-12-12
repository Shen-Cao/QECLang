"""Weight-three binary checks for the simplex code on nonzero binary labels."""
from math import isqrt

from qeclang.algebra import BinaryMatrix
from qeclang.algebra.binary import nonnegative_integer


def _admit(m, max_sites):
    m = nonnegative_integer(m, "m")
    if m < 2:
        raise ValueError("simplex dimension m must be at least two")
    max_sites = nonnegative_integer(max_sites, "max_sites")
    if m >= (max_sites + 1).bit_length():
        raise ValueError("simplex length exceeds max_sites")
    return m


def _triples(m):
    for k in range(1, m):
        top = 1 << k
        q = top >> 1
        for i in range(q):
            # Alternate the low half with a right rotation of the k-1
            # payload bits in the high half. The final vertex ends the path.
            rotated = (i >> 1) | ((i & 1) * (q >> 1))
            v = q + rotated
            for u in (i, i+1):
                if u < q:
                    yield ((u ^ v)-1, top+u-1, top+v-1)


def simplex_supports(m, *, max_sites=1_000_000):
    """Return the n-m ordered check supports for n=2**m-1 without packing.

    Column j represents the nonzero m-bit vector j+1. Each sorted triple
    has XOR zero in those labels. A label occurs on at most two path edges
    and as a difference on at most three edges of the next path.

    To see the latter bound, write i=2x+b. Below the fixed high bit the
    difference is (i+e) XOR rotate(i), where e is zero or one. For fixed
    b and e, each successive low bit determines the next bit of x, since
    the bit of i+e uses only earlier bits of x. The difference payload has
    even parity when e=0 and odd parity when e=1 and b=0. Thus at most
    three of the four cases can contribute to the same difference.

    In any nonempty set of rows, the highest participating path has an
    endpoint of odd degree. Hence the checks are independent, and the
    kernel consists exactly of linear functions on the labels.
    """
    return tuple(_triples(_admit(m, max_sites)))


def simplex_check(m, *, max_sites=1_000_000, max_bits=100_000_000):
    """Pack the same ordered supports under an n*(n-m) matrix bit ceiling."""
    m = _admit(m, max_sites)
    max_bits = nonnegative_integer(max_bits, "max_bits")
    # Solve n*(n-m) <= max_bits for the largest permitted n before
    # constructing either the length or any full-width row.
    permitted = (m + isqrt(m*m + 4*max_bits)) // 2
    if m >= (permitted + 1).bit_length():
        raise ValueError("simplex check exceeds max_bits")
    return BinaryMatrix(tuple((1 << a) | (1 << b) | (1 << c) for a, b, c in _triples(m)), (1 << m)-1)


__all__ = ["simplex_check", "simplex_supports"]
