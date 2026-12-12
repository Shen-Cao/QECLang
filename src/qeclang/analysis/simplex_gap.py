"""Exact syndrome fibers and fractional optima for the simplex–repetition product."""
from fractions import Fraction

from qeclang.algebra.binary import nonnegative_integer
from qeclang.constructions.simplex import simplex_supports
from qeclang.constructions.simplex_product import simplex_product_shape


def _ratio(x):
    return [x.numerator, x.denominator]


def simplex_gap(m, length=None, *, max_integer_bits=4096):
    """Evaluate the family identities with bounded integers and no check expansion.

    The Z syndrome is one on every simplex check at repetition index zero
    and zero elsewhere. Distances use the original physical Hamming metric.
    The price ratio and single-parity polytope value include *all* redundant
    combinations of X checks. Rational numbers use reduced numerator pairs.
    """
    if type(max_integer_bits) is not int or not 1 <= max_integer_bits <= 4096:
        raise ValueError("max_integer_bits must lie in 1..4096")
    if type(m) is not int or m < 2 or (length is not None and (type(length) is not int or length < 2)):
        raise ValueError("expected integer m and repetition length at least two")
    if max(m, (length or 0).bit_length()) > max_integer_bits:
        raise ValueError("symbolic inputs exceed max_integer_bits")
    shape = simplex_product_shape(m, length, max_sites=(1 << max_integer_bits)-1)
    b, n, r = shape["length"], shape["n"], shape["seed_rows"]
    d = (n+1)//2
    weight = d-1
    price = Fraction(n, 3)
    lines = n*(n-1)//6
    capacity = (n-1)//2
    if max(*shape.values(), lines).bit_length() > max_integer_bits:
        raise ValueError("symbolic outputs exceed max_integer_bits")
    return dict(schema="qeclang.simplex_gap.v1", m=m, length=b, n=shape["n_qubits"], k=m,
                rank_x=shape["x_checks"], rank_z=shape["z_checks"],
                d_x=b, d_z=d, distance=min(b, d), edges=shape["edges"],
                validation_work=shape["validation_work"],
                max_check_weight_upper=7, max_qubit_degree_upper=7,
                seed={"n": n, "rank": r, "distance": d, "max_column_weight_upper": 5},
                component="z", syndrome_slice=0, syndrome_weight=r, minimum_weight=weight,
                multiplicity=n, logical_classes=n, other_class_minimum=n,
                other_class_multiplicity=1+(b-1)*n, parity_available=False,
                line_count=lines, capacity=capacity, price_ratio=_ratio(price),
                all_check_lp=_ratio(price), additive_gap=_ratio(weight-price),
                obstruction_even_with_parity=price <= weight-2)


def _support(indices, size):
    if type(indices) not in (list, tuple) or len(indices) > size:
        raise ValueError("expected a bounded support list")
    previous = -1
    for i in indices:
        if type(i) is not int or not previous < i < size:
            raise ValueError("expected strictly increasing indices within the original width")
        previous = i


def _affine(label, n):
    for point in range(1, n+1):
        if not (label & point).bit_count() % 2:
            yield point-1


def simplex_z_word(m, label=1, length=None, *, max_sites=1_000_000):
    """Give a minimum word in one logical class and its ordered syndrome support.

    Label zero denotes the all-ones projection. Every nonzero m-bit label
    indexes a distinct globally minimizing correction.
    """
    shape = simplex_product_shape(m, length, max_sites=max_sites)
    b, n = shape["length"], shape["n"]
    label = nonnegative_integer(label, "label")
    if label > n:
        raise ValueError("logical label exceeds the simplex dimension")
    return {"label": label, "z": [i*b for i in _affine(label, n)],
            "sx": [i*b for i in range(shape["seed_rows"])]}


def _verify_syndrome(shape, support):
    """Check Hx z in sparse coordinates without materializing either product matrix."""
    b, n = shape["length"], shape["n"]
    columns = [[] for _ in range(n)]
    for i, row in enumerate(simplex_supports(shape["m"], max_sites=n)):
        for j in row:
            columns[j].append(i)
    pending = {i*b for i in range(shape["seed_rows"])}
    projection = set()
    for site in support:
        if site < n*b:
            point, level = divmod(site, b)
            projection.symmetric_difference_update((point,))
            pending.symmetric_difference_update(i*b+level for i in columns[point])
        else:
            row, edge = divmod(site-n*b, b-1)
            pending.symmetric_difference_update((row*b+edge, row*b+edge+1))
    if pending:
        raise ValueError("word does not have the designated first-slice syndrome")
    return projection


def classify_simplex_z(m, support, length=None, *, max_sites=1_000_000):
    """Validate a correction and classify it modulo the product Z stabilizers."""
    shape = simplex_product_shape(m, length, max_sites=max_sites)
    _support(support, shape["n_qubits"])
    projection = _verify_syndrome(shape, support)
    n = shape["n"]
    label = sum(1 << j for j in range(shape["m"]) if (1 << j)-1 not in projection)
    if projection != set(_affine(label, n)):
        raise ArithmeticError("projected correction is not an affine simplex word")
    return {"label": label, "weight": len(support), "class_minimum": len(projection),
            "minimum_in_class": len(support) == len(projection),
            "global_minimum": len(support) == (n-1)//2}


def slice_mixture(t):
    """Decompose one-third marginals on a slice into vectors of parity t mod 2.

    The distribution is supported on all ones and a uniform word of
    weight zero (even t) or one (odd t). Outside the slice every bit is
    zero. The empty restriction is the deterministic zero assignment.
    """
    t = nonnegative_integer(t, "slice weight")
    if t in (1, 2):
        raise ValueError("a nonempty simplex dual support has length at least three")
    if not t:
        mass = Fraction(0)
    elif t % 2:
        mass = Fraction(t-3, 3*(t-1))
    else:
        mass = Fraction(1, 3)
    return dict(size=t, rhs=t % 2, ones_mass=_ratio(mass),
                uniform_weight=t % 2, uniform_mass=_ratio(1-mass))


def inspect_simplex_xor(m, indices, length=None, *, max_sites=1_000_000):
    """Inspect the local parity mixture for any combination of original X checks."""
    shape = simplex_product_shape(m, length, max_sites=max_sites)
    _support(indices, shape["x_checks"])
    seed = simplex_supports(shape["m"], max_sites=shape["n"])
    touched = set()
    for i in indices:
        check, j = divmod(i, shape["length"])
        if not j:
            touched.symmetric_difference_update(seed[check])
    return {"slice_labels": sorted(i+1 for i in touched), **slice_mixture(len(touched))}


__all__ = ["simplex_gap", "simplex_z_word", "classify_simplex_z", "inspect_simplex_xor", "slice_mixture"]
