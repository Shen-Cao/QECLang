"""Construct sparse walks on translated square cells in product-group coordinates."""
from .binomial_lattice import product_component_radices
from .binomial_product_source import ProductSource, product_parameters


def product_geometry(lift, component, review, work):
    """Decode the component ID and prepare the two raw positive edge offsets per axis."""
    orders = lift.a.orders
    supports = lift.a.rows[0][0].terms, lift.b.rows[0][0].terms
    p, q, volume = product_parameters(orders, supports, work)
    source = ProductSource(orders, p, q, volume, review["source"])
    radices = product_component_radices(source, work)
    _, a1 = sorted(supports[0])
    b0, _ = sorted(supports[1])
    anchor = [0] * len(orders)
    total = 1
    for i in reversed(range(len(orders))):
        work.charge()
        component, anchor[i] = divmod(component, radices[i])
        total *= radices[i]
    if component or total != review["k"]//2:
        raise ArithmeticError("component decomposition disagrees with checked dimension")
    primal = ((p, a1, 0), (q, tuple(-x for x in b0), volume))
    right = tuple(step-origin for step, origin in zip(p, b0))
    top = tuple(step+origin for step, origin in zip(q, a1))
    dual = ((p, right, volume), (q, top, 0))
    return anchor, primal, dual


def product_walk(orders, axes, anchor, winding):
    """Flatten each shifted edge site in original last-factor-fast ordering.

    One coordinate unit computes the digit of the physical qubit, folds it
    into its flat block index, and advances the vertex on that cyclic factor.
    """
    vertex, sites = list(anchor), set()
    for amount, (step, offset, block) in zip(winding, axes):
        forward = amount > 0
        for _ in range(abs(amount)):
            flat = 0
            for i, order in enumerate(orders):
                delta = step[i]
                origin = vertex[i] if forward else vertex[i]-delta
                flat = flat*order + (origin+offset[i]) % order
                vertex[i] = (vertex[i]+delta if forward else origin) % order
            site = block+flat
            if site in sites:
                raise ArithmeticError("a minimum product-group path repeated an edge")
            sites.add(site)
    if vertex != anchor:
        raise ArithmeticError("a certified product period did not close its physical path")
    return sorted(sites)
