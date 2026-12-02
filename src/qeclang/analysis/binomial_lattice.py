"""Exact two-dimensional congruence lattice arithmetic for binary binomial lifts."""


def gcd_pair(a, b, work):
    while b:
        work.charge()
        a, b = b, a % b
    return a


def _positive(vector):
    x, y = vector
    return (-x, -y) if x < 0 or (x == 0 and y < 0) else vector


def _norm2(vector):
    x, y = vector
    return x*x + y*y


def bezout_first(a, b, work):
    """Return gcd(a,b) and its Bezout coefficient of a, charging each division."""
    h, remainder = a, b
    coefficient, next_coefficient = 1, 0
    while remainder:
        work.charge()
        quotient, r = divmod(h, remainder)
        h, remainder = remainder, r
        coefficient, next_coefficient = next_coefficient, coefficient - quotient*next_coefficient
    return h, coefficient


def _constraint_basis(order, p, q, work):
    """Give the component count and Hermite basis for one linear congruence."""
    # A Bezout coefficient of p is an inverse of p/h modulo order/h.
    h, coefficient = bezout_first(p, order, work)
    g = gcd_pair(h, q, work)
    work.charge()
    width, height = order//h, h//g
    return g, width, (-(q//g)*coefficient) % width, height


def _gauss_reduce(u, v, work):
    while True:
        work.charge()
        u, v = sorted((_positive(u), _positive(v)), key=lambda w: (_norm2(w), w))
        square = _norm2(u)
        dot = u[0]*v[0] + u[1]*v[1]
        if 2*abs(dot) <= square:
            return u, v
        # Nearest integer; at a half-integer tie choose away from zero.
        nearest = (2*abs(dot) + square) // (2*square)
        if dot < 0:
            nearest = -nearest
        v = v[0]-nearest*u[0], v[1]-nearest*u[1]


def reduced_kernel_basis(order, p, q, work):
    """Construct the cyclic kernel's Hermite basis and Gauss-reduce it."""
    g, width, offset, height = _constraint_basis(order, p, q, work)
    return g, _gauss_reduce((width, 0), (offset, height), work)


def _extend_hnf(basis, order, p, q, work):
    a, b, c = basis
    work.charge()
    alpha, beta = (a*p) % order, (b*p+c*q) % order
    radix, width, offset, height = _constraint_basis(order, alpha, beta, work)
    work.charge()
    new_a = a*width
    return (new_a, (a*offset+b*height) % new_a, c*height), radix


def product_component_radices(source, work):
    """Prefix component multiplicities in the source's declared factor order.

    Fixing the coordinates before axis i leaves the coefficient kernel of
    those axes. Its image on axis i consists of multiples of the new radix.
    Successive least residues therefore index the cosets without listing them.
    """
    basis = (1, 0, 1)
    radices = []
    for order, p, q in zip(source.orders, source.p, source.q):
        basis, radix = _extend_hnf(basis, order, p, q, work)
        radices.append(radix)
    return tuple(radices)


def reduced_product_basis(source, work):
    """Intersect the coordinate congruences in two integer unknowns.

    The current basis columns are (a,0) and (b,c). Substitute their integer
    coefficients into the next modular equation, solve that equation and
    compose the bases. Reducing b modulo the new a keeps all basis entries
    bounded by the current lattice index.
    """
    basis = (1, 0, 1)
    for order, p, q in zip(source.orders, source.p, source.q):
        basis, _ = _extend_hnf(basis, order, p, q, work)
    a, b, c = basis
    return source.volume//(a*c), _gauss_reduce((a, 0), (b, c), work)


def checked_basis_distance(source, components, basis, work):
    """Verify the kernel basis and minimize the Manhattan norm on four vectors.

    For a Euclidean Gauss-reduced basis (u,v), the height of v perpendicular to u
    is at least sqrt(3)*|u|/2. Any Manhattan minimizer i*u+j*v has Euclidean
    length at most sqrt(2)*|u|. The height gives |j| <= 1, and projecting onto u
    then gives |i| <= sqrt(2) + 1/2 < 2. Signs leave four nonzero candidates.
    """
    (a, b), (c, d) = basis
    for order, p, q in zip(source.orders, source.p, source.q):
        work.charge()
        if (p*a + q*b) % order or (p*c + q*d) % order:
            raise ValueError("basis vector fails a cyclic congruence")
    if abs(a*d-b*c) != source.volume//components:
        raise ValueError("basis determinant differs from the period lattice index")
    square = a*a + b*b
    if square > c*c+d*d or 2*abs(a*c+b*d) > square:
        raise ValueError("basis is not Euclidean Gauss-reduced")
    distances = []
    for x, y in ((a, b), (c, d), (a+c, b+d), (a-c, b-d)):
        work.charge()
        distances.append(abs(x) + abs(y))
    return min(distances)
