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
        if type(site) is not int:
            raise ValueError("physical site must be an integer")
        if site.bit_length() > integer_bits:
            raise WorkLimitExceeded("physical site exceeds max_integer_bits")
        if not previous < site < 2*order:
            raise ValueError("physical support must list sorted, distinct in-range integer sites")
        previous = site
        tail, head, dx, dy = _incidence(site, sector, order, a, b)
        if (tail+offset) % components != component or (head+offset) % components != component:
            raise ValueError("physical support leaves its declared torus component")
        adjacent.setdefault(tail, []).append((edge_id, head, dx, dy))
        adjacent.setdefault(head, []).append((edge_id, tail, -dx, -dy))
    if any(len(row) % 2 for row in adjacent.values()):
        raise ValueError("physical operator has a nonzero CSS syndrome")
    used = bytearray(len(sites))
    first = second = 0
    for start, row in adjacent.items():
        if not row:
            continue
        vertex = start
        x = y = 0
        while adjacent[vertex]:
            edge, other, dx, dy = adjacent[vertex].pop()
            if not used[edge]:
                used[edge] = 1
                vertex = other
                x += dx
                y += dy
        if vertex != start:
            raise ValueError("physical edge traversal failed to close")
        i, j = period_class((x, y), basis)
        first ^= i
        second ^= j
    return first, second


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
