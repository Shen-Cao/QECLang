"""Source admission and finite chart data for binary scalar cyclic lifts."""
from dataclasses import asdict, dataclass, fields
from types import MappingProxyType

from qeclang.algebra.polynomial import WorkLimitExceeded
from qeclang.constructions import LiftedProduct
from qeclang.constructions.records import fingerprint

SCHEMA = "qeclang.cyclic_quotient_certificate.v1"


@dataclass(frozen=True, slots=True)
class CyclicQuotientLimits:
    """Source degree, term count, arithmetic and sparse input/output limits.

    Before packing seed polynomials or the modulus, charge L coefficient
    positions and one group per supplied term. Multiplication and division use
    ArithmeticBudget's coefficient-loop charges. Ordinary products may need
    up to 2L+1 bits. Counts exclude Python overhead, wire encoding and hashing.
    """
    max_order: int = 4096
    max_terms: int = 100_000
    max_steps: int = 10_000_000
    max_input_sites: int = 100_000
    max_output_sites: int = 100_000

    def __post_init__(self):
        for item in fields(self):
            value = getattr(self, item.name)
            if type(value) is not int or not 0 <= value < 2**63:
                raise ValueError(f"{item.name} must be a nonnegative bounded integer")


class UnsupportedChart(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Source:
    order: int
    modulus: int
    fingerprint: str
    checks: MappingProxyType


def admit_source(lift, limits, budget):
    if not isinstance(lift, LiftedProduct) or not isinstance(limits, CyclicQuotientLimits):
        raise TypeError("expected a LiftedProduct and CyclicQuotientLimits")
    if len(lift.a.orders) != 1 or lift.a.shape != (1,1) or lift.b.shape != (1,1):
        raise UnsupportedChart("requires two scalar seeds over one cyclic factor")
    order, = lift.a.orders
    if order > limits.max_order:
        raise WorkLimitExceeded("cyclic order exceeds max_order")
    supports = (lift.a.rows[0][0].terms, lift.b.rows[0][0].terms)
    count = sum(len(terms) for terms in supports)
    if count > limits.max_terms:
        raise WorkLimitExceeded("combined cyclic seed supports exceed max_terms")
    budget.charge(order+count)
    modulus = (1 << order) | 1
    words = []
    for terms in supports:
        direct = inverse = 0
        for (i,) in terms:
            direct |= 1 << i
            inverse |= 1 << (-i % order)
        words.append((direct,inverse))
    (a, astar), (b, bstar) = words
    return Source(order, modulus, fingerprint(lift), MappingProxyType({"x":(bstar,a), "z":(astar,b)}))


@dataclass(frozen=True, slots=True)
class SectorChart:
    s: int
    t: int
    h: int
    s_prime: int
    t_prime: int
    alpha: int
    beta: int
    g: int
    h_prime: int
    F: int
    gamma: int
    delta: int

    def wire(self):
        return {key: hex(value) for key, value in asdict(self).items()}


SECTOR_FIELDS = tuple(field.name for field in fields(SectorChart))


@dataclass(frozen=True, slots=True)
class Chart:
    order: int
    modulus: int
    source: str
    sectors: MappingProxyType

    @property
    def n(self):
        return 2*self.order

    @property
    def rank_x(self):
        return self.order-(self.sectors["z"].g.bit_length()-1)

    @property
    def rank_z(self):
        return self.order-(self.sectors["x"].g.bit_length()-1)

    @property
    def k(self):
        return self.n-self.rank_x-self.rank_z

    def claim(self):
        return {"n":self.n, "k":self.k, "rank_x":self.rank_x, "rank_z":self.rank_z}

    def certificate(self):
        return {"schema":SCHEMA, "source":self.source, "order":self.order, "claim":self.claim(),
                "sectors":{s: entry.wire() for s, entry in self.sectors.items()}}
