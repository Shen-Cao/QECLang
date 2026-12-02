"""Canonical HNF and per-coset winding from verified periods and physical Euler trails."""
from dataclasses import dataclass

from ..binomial_product_winding import prefix_radices
from ..binomial_winding import euler_displacements, period_class
from .section import Section, prepare_section


def canonical_basis(reduced, work):
    """Recover the column HNF (a,0),(b,c) from any signed full-rank basis."""
    (ux, uy), (vx, vy) = reduced
    old_r, r = abs(uy), abs(vy)
    old_s, s = 1, 0
    old_t, t = 0, 1
    while r:
        work.charge()
        ratio, remainder = divmod(old_r, r)
        old_r, r = r, remainder
        old_s, s = s, old_s-ratio*s
        old_t, t = t, old_t-ratio*t
    work.charge()
    c = old_r
    if not c:
        raise ValueError("supplied period basis has rank below two")
    a, remainder = divmod(abs(ux*vy-uy*vx), c)
    if remainder or a == 0:
        raise ValueError("period determinant is inconsistent with its y-coordinate gcd")
    b = ((-old_s if uy < 0 else old_s)*ux + (-old_t if vy < 0 else old_t)*vx) % a
    return ((a, 0), (b, c))


def _component(raw, sector, orders, a, b, p, q, radices, components, locator, work):
    work.coordinates(len(orders))
    work.usage["located_vertices"] += 1
    digits = [0]*len(orders)
    for i in reversed(range(len(orders))):
        raw, digits[i] = divmod(raw, orders[i])
        if sector == "x":
            # The physical Z row labels the face. The section is in primal coordinates.
            digits[i] = (digits[i]+b[0][i]-a[1][i]) % orders[i]
    if raw:
        raise ValueError("incident check label exceeds the group volume")
    component, coords = locator.locate(digits)
    if type(component) is not int or not 0 <= component < components:
        raise ValueError("located component exceeds the independently checked quotient")
    x, y = coords
    if any(type(z) is not int or z.bit_length() > work.limits.max_integer_bits for z in (x, y)):
        raise ValueError("invalid grid displacement returned by component locator")
    label = component
    for i in reversed(range(len(orders))):
        label, anchor = divmod(label, radices[i])
        if (anchor + x*p[i] + y*q[i]) % orders[i] != digits[i]:
            raise ValueError("component locator displacement fails a physical coordinate equation")
    if label:
        raise ValueError("component number exceeds its independent prefix radices")
    return component


@dataclass(frozen=True)
class EulerChart:
    p: tuple[int, ...]
    q: tuple[int, ...]
    radices: tuple[int, ...]
    locator: Section
    section_steps: int


def prepare_chart(orders, a, b, basis, components, work):
    """Independently check the section against prefix minors and the verified HNF."""
    p, q = [], []
    for i, m in enumerate(orders):
        work.charge()
        p.append((a[1][i]-a[0][i]) % m)
        q.append((b[1][i]-b[0][i]) % m)
    radices, index = prefix_radices(orders, p, q, work)
    if index != components:
        raise ValueError("component index differs from independently checked distance evidence")
    before_section = work.usage["steps"]
    locator = prepare_section(orders, p, q, work)
    if tuple(radices) != tuple(locator.radices) or basis != tuple(tuple(col) for col in locator.basis):
        raise ValueError("locator presentation differs from the checked prefix indices or HNF")
    return EulerChart(tuple(p), tuple(q), tuple(radices), locator, work.usage["steps"]-before_section)


def logical_components(graphs, residuals, orders, a, b, basis, components, work, *, chart=None):
    if not any(residuals.values()):
        return []
    if chart is None:
        chart = prepare_chart(orders, a, b, basis, components, work)
    totals = {}
    for sector in ("x", "z"):
        for root, displacement in euler_displacements(graphs[sector], len(residuals[sector])):
            work.charge()
            h1 = period_class(displacement, basis)
            component = _component(root, sector, orders, a, b, chart.p, chart.q, chart.radices,
                                   components, chart.locator, work)
            both = totals.setdefault(component, {"x": [0, 0], "z": [0, 0]})
            both[sector][0] ^= h1[0]
            both[sector][1] ^= h1[1]
    return [{"component": key, **values} for key, values in sorted(totals.items())
            if any(values["x"]) or any(values["z"])]
