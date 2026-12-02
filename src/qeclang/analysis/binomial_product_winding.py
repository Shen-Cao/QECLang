"""Independent component numbering and original incidences of a product-group witness."""
from dataclasses import dataclass

from .binomial_lattice import gcd_pair
from .binomial_winding import attach, validate_site, winding_class


def prefix_radices(orders, p, q, work):
    """Return successive component-index ratios by streaming the new maximal minors.

    Appending m scales every prior minor by m. A replacement of the new
    diagonal contributes one of two single-translation minors or one mixed
    minor for each earlier factor. Even when a prefix index is one, the next
    prefix can have several components.
    """
    previous = volume = 1
    radices = []
    for i, m in enumerate(orders):
        work.charge()
        g = m*previous
        for translation in (p[i], q[i]):
            if g == 1:
                break
            work.charge()
            g = gcd_pair(g, volume*translation, work)
        for j in range(i):
            if g == 1:
                break
            work.charge()
            cross = p[j]*q[i] - p[i]*q[j]
            g = gcd_pair(g, (volume//orders[j])*abs(cross), work)
        radix, remainder = divmod(g, previous)
        if remainder or radix == 0 or m % radix:
            raise ValueError("inconsistent prefix component indices")
        radices.append(radix)
        previous = g
        volume *= m
    return radices, previous


@dataclass(frozen=True)
class ProductWitnessGeometry:
    orders: tuple
    volume: int
    a: tuple
    b: tuple
    component_anchor: tuple
    operator_anchor: tuple
    vertex_label: int
    face_label: int

    @classmethod
    def from_lift(cls, lift, component, components, offset, work):
        orders = lift.a.orders
        a, b = (tuple(sorted(seed.rows[0][0].terms)) for seed in (lift.a, lift.b))
        p, q = [], []
        for i, m in enumerate(orders):
            work.charge()
            p.append((a[1][i]-a[0][i]) % m)
            q.append((b[1][i]-b[0][i]) % m)
        radices, index = prefix_radices(orders, p, q, work)
        if index != components:
            raise ValueError("prefix minors disagree with the certified component count")
        anchor = [0]*len(orders)
        label = component
        for i in reversed(range(len(orders))):
            work.charge()
            label, anchor[i] = divmod(label, radices[i])
        if label:
            raise ValueError("component number exceeds its mixed-radix domain")
        shifted = []
        vertex_label = face_label = 0
        for i, m in enumerate(orders):
            work.charge()
            site = (anchor[i]+offset[0]*p[i]+offset[1]*q[i]) % m
            shifted.append(site)
            vertex_label = vertex_label*m + site
            # Original Z-check face label s has lower-left vertex s+b0-a1.
            face_label = face_label*m + (site-b[0][i]+a[1][i]) % m
        return cls(orders, lift.a.group_size, a, b, tuple(anchor), tuple(shifted), vertex_label, face_label)

    def support_class(self, sites, sector, basis, bits, *, primary):
        adjacent = physical_graph(sites, sector, self.orders, self.volume, self.a, self.b, bits)
        anchor = self.vertex_label if sector == "z" else self.face_label
        if primary and anchor not in adjacent:
            raise ValueError("operator offset does not reach an incident vertex in the declared component")
        # Every edge preserves its H coset. For a connected counterpart one
        # shared physical qubit with the primary binds that coset as well.
        return winding_class(adjacent, len(sites), basis, connected=True)


def physical_graph(sites, sector, orders, volume, a, b, bits):
    """Build adjacency on original ordered check labels, charging no work to absent sites."""
    if sector == "z":
        vv = a[1], a[0], -1, 1, 0
        cc = b[0], b[1], 1, 0, 1
    else:
        vv = b[1], b[0], -1, 0, 1
        cc = a[0], a[1], 1, 1, 0
    adjacent = {}
    previous = -1
    for edge_id, site in enumerate(sites):
        validate_site(site, previous, volume, bits)
        previous = site
        block, j = divmod(site, volume)
        lo, hi, sign, dx, dy = cc if block else vv
        tail = head = 0
        stride = 1
        for i in reversed(range(len(orders))):
            m = orders[i]
            j, digit = divmod(j, m)
            tail += ((digit+sign*lo[i]) % m)*stride
            head += ((digit+sign*hi[i]) % m)*stride
            stride *= m
        attach(adjacent, edge_id, tail, head, dx, dy)
    return adjacent
