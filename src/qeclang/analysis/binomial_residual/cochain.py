"""Raw check incidence and componentwise homology from section jumps."""
from dataclasses import dataclass
from types import MappingProxyType

SECTORS = ("x", "z")

def _toggle(indices, value):
    if value in indices:
        indices.remove(value)
    else:
        indices.add(value)


@dataclass(frozen=True, slots=True)
class PhysicalGeometry:
    """Primal vertices and dual check rows in the source's mixed-radix order."""

    orders: tuple[int, ...]
    volume: int
    p: tuple[int, ...]
    q: tuple[int, ...]
    face_shift: tuple[int, ...]
    edges: MappingProxyType

    @classmethod
    def from_lift(cls, lift, volume, work):
        orders = lift.a.orders
        # The distance reader has already confirmed each term's width and arity.
        for _ in orders:
            work.charge()
        a0, a1 = sorted(lift.a.rows[0][0].terms)
        b0, b1 = sorted(lift.b.rows[0][0].terms)
        p = tuple((y-x) % m for x,y,m in zip(a0,a1,orders))
        q = tuple((y-x) % m for x,y,m in zip(b0,b1,orders))
        face_shift = tuple(b-a for b,a in zip(b0,a1))
        edges = {
            ("z",0): (tuple(-a for a in a1), tuple(-a for a in a0), (1,0)),
            ("z",1): (b0,b1,(0,1)),
            ("x",0): (tuple(-b for b in b1), tuple(-b for b in b0), (0,1)),
            ("x",1): (a0,a1,(1,0)),
        }
        return cls(orders, volume, p, q, face_shift, MappingProxyType(edges))

    def edge(self, site, sector, *, common):
        block, j = divmod(site, self.volume)
        left, right, unit = self.edges[sector,block]
        tail, head = [0]*len(self.orders), [0]*len(self.orders)
        for i in reversed(range(len(self.orders))):
            m = self.orders[i]
            j, coordinate = divmod(j, m)
            if common and sector == "x":
                coordinate += self.face_shift[i]
            tail[i], head[i] = (coordinate+left[i]) % m, (coordinate+right[i]) % m
        return tuple(tail), tuple(head), unit

    def flatten(self, vertex):
        result = 0
        for digit, order in zip(vertex, self.orders):
            result = result*order+digit
        return result


def raw_syndrome(geometry, errors, work):
    syndrome = {}
    for sector in SECTORS:
        odd = set()
        for site in errors[sector]:
            work.coordinates(len(geometry.orders))
            tail, head, _ = geometry.edge(site, sector, common=False)
            _toggle(odd, geometry.flatten(tail))
            _toggle(odd, geometry.flatten(head))
        syndrome["z_checks" if sector == "x" else "x_checks"] = sorted(odd)
    return syndrome


def logical_components(geometry, section, errors, work):
    located, classes = {}, {}
    arity = len(geometry.orders)
    (a, _), (b, c) = section.basis

    def locate(vertex):
        if vertex not in located:
            work.coordinates(arity)
            located[vertex] = section.locate(vertex)
            work.used["located_vertices"] += 1
        return located[vertex]

    for sector_index, sector in enumerate(SECTORS):
        for site in errors[sector]:
            work.coordinates(arity)
            tail, head, (dx,dy) = geometry.edge(site, sector, common=True)
            component, (x,y) = locate(tail)
            other, (u,v) = locate(head)
            j, rem_y = divmod(y+dy-v, c)
            i, rem_x = divmod(x+dx-u-b*j, a)
            if component != other or rem_y or rem_x:
                raise ArithmeticError("oriented physical edge does not close in its section lattice")
            labels = classes.setdefault(component, [0,0])
            labels[sector_index] ^= (i % 2) | ((j % 2) << 1)
    return [{"component": key, "x": [x & 1, x >> 1], "z": [z & 1, z >> 1]}
            for key, (x,z) in sorted(classes.items()) if x or z]
