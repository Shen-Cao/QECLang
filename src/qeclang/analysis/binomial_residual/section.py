"""Canonical bounded lifts of abelian-group vertices to a coset anchor and two grid coordinates."""
from dataclasses import dataclass

from ..binomial_lattice import bezout_first


@dataclass(frozen=True, slots=True)
class _Stage:
    order: int
    p: int
    q: int
    beta: int
    h: int
    radix: int
    width: int
    height: int
    inverse_alpha: int
    inverse_beta: int
    old: tuple[int, int, int]
    new: tuple[int, int, int]


@dataclass(frozen=True, slots=True)
class Section:
    stages: tuple[_Stage, ...]
    basis: tuple[tuple[int, int], tuple[int, int]]
    radices: tuple[int, ...]

    def locate(self, vertex):
        """Return (component, (x,y)) with vertex = anchor + x*P + y*Q.

        The caller admits the canonical group vertex and charges one coordinate
        group per factor. All inverses are shared across calls. Reducing each
        intermediate solution modulo the new prefix kernel keeps it bounded.
        """
        if len(vertex) != len(self.stages):
            raise ValueError("vertex dimension differs from the section")
        x = y = component = 0
        for coordinate, stage in zip(vertex, self.stages):
            delta = (coordinate-stage.p*x-stage.q*y) % stage.order
            digit = delta % stage.radix
            rhs = delta-digit
            ell = ((rhs//stage.radix)*stage.inverse_beta) % stage.height
            k = (((rhs-stage.beta*ell)//stage.h)*stage.inverse_alpha) % stage.width
            a, b, c = stage.old
            new_a, new_b, new_c = stage.new
            x += a*k+b*ell
            carry, y = divmod(y+c*ell, new_c)
            x = (x-carry*new_b) % new_a
            component = component*stage.radix+digit
        return component, (x, y)


def prepare_section(orders, p, q, work):
    """Compile a reusable section via one homogeneous kernel update per factor.

    Three arithmetic groups visit each factor: substitution, its two modular
    inverse moduli, and the HNF update. Every Bezout division is also charged.
    """
    stages, radices = [], []
    a, b, c = 1, 0, 1
    for n, pi, qi in zip(orders, p, q):
        work.charge()
        alpha, beta = (a*pi) % n, (b*pi+c*qi) % n
        h, inverse_alpha = bezout_first(alpha, n, work)
        radix, inverse_beta = bezout_first(beta, h, work)
        work.charge()
        width, height = n//h, h//radix
        offset = (-(beta//radix)*inverse_alpha) % width
        work.charge()
        old = a, b, c
        new_a = a*width
        a, b, c = new_a, (a*offset+b*height) % new_a, c*height
        stages.append(_Stage(n, pi, qi, beta, h, radix, width, height, inverse_alpha,
                             inverse_beta, old, (a,b,c)))
        radices.append(radix)
    return Section(tuple(stages), ((a,0),(b,c)), tuple(radices))
