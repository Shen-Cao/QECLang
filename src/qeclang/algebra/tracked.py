"""Internal producer kernels retaining GF(2) generator combinations.

Callers validate packed rows and bound workspace before entering these routines.
The supplied work meter charges one unit per input row and reduction iteration;
units are deterministic proxies, not elapsed or bit-level complexity.
"""


def tracked_basis(rows, work):
    """Return least-pivot echelon rows paired with original-generator coefficients."""
    basis = {}
    for index, original in enumerate(rows):
        work.charge()
        row, coefficients = original, 1 << index
        while row:
            work.charge()
            pivot = (row & -row).bit_length() - 1
            if pivot not in basis:
                basis[pivot] = row, coefficients
                break
            row ^= basis[pivot][0]
            coefficients ^= basis[pivot][1]
    return basis


def tracked_reduce(word, basis, work):
    """Return membership coefficients, or the first uncovered physical pivot."""
    coefficients = 0
    while word:
        work.charge()
        pivot = (word & -word).bit_length() - 1
        if pivot not in basis:
            return None, pivot
        word ^= basis[pivot][0]
        coefficients ^= basis[pivot][1]
    return coefficients, None
