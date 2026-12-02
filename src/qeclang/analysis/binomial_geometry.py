"""Shortest periods and minimum opposite-sector conjugates in a verified two-dimensional lattice."""
from .binomial_lattice import _positive


def manhattan(vector):
    return abs(vector[0]) + abs(vector[1])


def _det(u, v):
    return u[0]*v[1] - u[1]*v[0]


def shortest_winding(basis, *, parity=None):
    """Select a shortest period of an optional mod-two class in the supplied basis.

    The basis must already satisfy the binomial distance certificate. A class
    with no globally shortest representative raises ValueError. Resolve ties
    by lexicographic order after making the first nonzero coordinate positive.
    """
    (a, b), (c, d) = basis
    candidates = (((a,b), (1,0)), ((c,d), (0,1)), ((a+c,b+d), (1,1)), ((a-c,b-d), (1,1)))
    length = min(manhattan(v) for v, _ in candidates)
    if parity is not None:
        parity = tuple(parity)
        if len(parity) != 2 or any(type(p) is not int or p not in (0, 1) for p in parity):
            raise ValueError("expected two binary period-basis coefficients")
    selected = [_positive(v) for v, cls in candidates if manhattan(v) == length and (parity is None or cls == parity)]
    if not selected:
        raise ValueError("homology class has no representative at the certified distance")
    return min(selected)


def optimal_conjugate(basis, winding):
    """Minimize odd intersection with a shortest winding in a verified reduced basis.

    Choose a basis complement t. Periods of odd intersection are k*w+j*t for
    odd j. The continuous minimum for j=1 is rho=abs(det(w,t))/max(abs(w)).
    Rounding k costs at most |w|_1/2. Minimality of w gives rho >= |w|_1/2,
    so |j|>=3 cannot improve the integer optimum. For j=1 it suffices to test
    integers adjacent to the coordinate breakpoints of the convex norm.
    """
    u, v = basis
    index = abs(_det(u, v))
    t = next((t for t in (u, v) if abs(_det(winding, t)) == index), None)
    if t is None or index == 0:
        raise ValueError("shortest winding must extend to a basis with a supplied vector")
    shifts = set()
    for w_i, t_i in zip(winding, t):
        if w_i:
            shifts.update(((-t_i)//w_i, -(t_i//w_i)))
    x, y = winding
    candidates = (_positive((t[0] + shift*x, t[1] + shift*y)) for shift in shifts)
    return min(candidates, key=lambda c: (manhattan(c), c))
