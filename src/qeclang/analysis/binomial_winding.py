"""Sparse incidence and mod-two winding of supplied physical edge sets."""
from qeclang.algebra.polynomial import WorkLimitExceeded


def period_class(vector, basis):
    """Return coordinates modulo two only after verifying integral membership."""
    (ux, uy), (vx, vy) = basis
    det = ux*vy - uy*vx
    x, y = vector
    i, rem_i = divmod(x*vy-y*vx, det)
    j, rem_j = divmod(ux*y-uy*x, det)
    if rem_i or rem_j:
        raise ValueError("displacement is outside the certified period lattice")
    return i % 2, j % 2


def _incidence(site, sector, order, a, b):
    """Tail, head and unit displacement in the primal vertex or dual face graph."""
    if site < order:
        if sector == "z":
            return (site-a[1]) % order, (site-a[0]) % order, 1, 0
        return (site-b[1]) % order, (site-b[0]) % order, 0, 1
    j = site-order
    if sector == "z":
        return (j+b[0]) % order, (j+b[1]) % order, 0, 1
    return (j+a[0]) % order, (j+a[1]) % order, 1, 0


def validate_site(site, previous, volume, integer_bits):
    if type(site) is not int:
        raise ValueError("physical site must be an integer")
    if site.bit_length() > integer_bits:
        raise WorkLimitExceeded("physical site exceeds max_integer_bits")
    if not previous < site < 2*volume:
        raise ValueError("physical support must list sorted, distinct in-range integer sites")


def attach(adjacent, edge_id, tail, head, dx, dy):
    adjacent.setdefault(tail, []).append((edge_id, head, dx, dy))
    adjacent.setdefault(head, []).append((edge_id, tail, -dx, -dy))


def euler_displacements(adjacent, count):
    """Yield one raw root and oriented grid displacement per nonempty Euler component."""
    if any(len(row) % 2 for row in adjacent.values()):
        raise ValueError("physical operator has a nonzero CSS syndrome")
    used = bytearray(count)
    for root, row in adjacent.items():
        if not row:
            continue
        stack = [root]
        x = y = 0
        while stack:
            edges = adjacent[stack[-1]]
            if not edges:
                stack.pop()
                continue
            edge, other, dx, dy = edges.pop()
            if not used[edge]:
                used[edge] = 1
                stack.append(other)
                x += dx
                y += dy
        yield root, (x, y)


def winding_class(adjacent, count, basis, *, connected):
    """Orient each Euler component by splicing closed walks at shared vertices."""
    first = second = 0
    for index, (_, displacement) in enumerate(euler_displacements(adjacent, count)):
        if connected and index:
            raise ValueError("minimum physical support must be connected")
        i, j = period_class(displacement, basis)
        first ^= i
        second ^= j
    return first, second


def support_class(sites, *, sector, order, a, b, components, component, basis, integer_bits):
    """Follow edge-disjoint closed trails; parallel physical edges have distinct IDs.

    The caller has admitted len(sites). Only incident check labels acquire
    adjacency lists. An even subgraph can split into several closed walks.
    Reversing any walk leaves its class unchanged in K/2K.
    """
    adjacent = {}
    previous = -1
    offset = b[0]-a[1] if sector == "x" else 0
    for edge_id, site in enumerate(sites):
        validate_site(site, previous, order, integer_bits)
        previous = site
        tail, head, dx, dy = _incidence(site, sector, order, a, b)
        if (tail+offset) % components != component or (head+offset) % components != component:
            raise ValueError("physical support leaves its declared torus component")
        attach(adjacent, edge_id, tail, head, dx, dy)
    return winding_class(adjacent, len(sites), basis, connected=False)


def overlap_is_odd(left, right):
    """Intersect two canonical supports without allocating a packed physical word."""
    i = j = 0
    odd = False
    while i < len(left) and j < len(right):
        a, b = left[i], right[j]
        if a == b:
            odd = not odd
            i += 1
            j += 1
        elif a < b:
            i += 1
        else:
            j += 1
    return odd
