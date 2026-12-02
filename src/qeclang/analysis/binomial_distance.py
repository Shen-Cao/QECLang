"""Symbolic rank and distance certificates for binary scalar cyclic two-binomial lifts.

For differences p and q of the two pairs of exponents, the connected square
cellulations have period lattice K = {(i,j): p*i+q*j = 0 modulo L}. Each torus
and its dual have minimum mod-two cycle weight equal to the shortest nonzero
Manhattan norm in K. The certificate supplies a Gauss-reduced basis of K.
"""
from dataclasses import asdict, dataclass

from qeclang.algebra.polynomial import WorkLimitExceeded
from qeclang.constructions.lifted import LiftedProduct
from qeclang.constructions.records import fingerprint
from . import binomial_lattice as lattice

SCHEMA = "qeclang.binomial_distance_certificate.v1"
_PARAMETERS = ("n", "k", "rank_x", "rank_z", "d_x", "d_z", "distance")


@dataclass(frozen=True)
class BinomialLimits:
    """Bound portable integers and charged arithmetic groups.

    max_integer_bits applies to source order/exponents, certificate integers
    and claimed parameters. Products and Gram entries use at most twice that
    width plus a constant. max_steps charges one group per source fingerprint,
    certificate syntax check, Euclidean division, initial basis construction,
    Gauss round, basis verification, candidate norm, and final claim release.
    Integer bit cost, JSON encoding and hashing are outside the step count.
    """
    max_integer_bits: int = 4096
    max_steps: int = 100_000

    def __post_init__(self):
        _bit_limit(self.max_integer_bits)
        if type(self.max_steps) is not int or not 0 <= self.max_steps < 2**63:
            raise ValueError("max_steps must be a nonnegative bounded integer")


def _bit_limit(bits):
    if type(bits) is not int or not 0 <= bits <= 4096:
        raise ValueError("max_integer_bits must be between 0 and 4096")


class _Work:
    def __init__(self, limits):
        if not isinstance(limits, BinomialLimits):
            raise TypeError("expected BinomialLimits")
        self.limits, self.steps = limits, 0

    def charge(self):
        if self.steps >= self.limits.max_steps:
            raise WorkLimitExceeded("binomial lattice arithmetic exceeds max_steps")
        self.steps += 1


class _Unsupported(ValueError):
    pass


def _keys(data, expected):
    return type(data) is dict and len(data) == len(expected) and all(k in data for k in expected)


def _integer(value, bits, *, signed=False):
    if type(value) is not int or (not signed and value < 0):
        raise ValueError("invalid binomial certificate integer")
    if value.bit_length() > bits:
        raise WorkLimitExceeded("binomial integer exceeds max_integer_bits")


def validate_binomial_certificate(certificate, *, max_integer_bits=4096):
    """Admit only finite fixed-arity wire data before independent scientific checking."""
    _bit_limit(max_integer_bits)
    if not _keys(certificate, ("schema", "source", "basis", "claim")) or certificate["schema"] != SCHEMA:
        raise ValueError("invalid binomial certificate fields or schema")
    source, basis, claim = certificate["source"], certificate["basis"], certificate["claim"]
    if type(source) is not str or len(source) != 64 or any(c not in "0123456789abcdef" for c in source):
        raise ValueError("invalid binomial construction fingerprint")
    if type(basis) is not list or len(basis) != 2:
        raise ValueError("period basis must contain two vectors")
    for vector in basis:
        if type(vector) is not list or len(vector) != 2:
            raise ValueError("period basis vectors require two coordinates")
        for component in vector:
            _integer(component, max_integer_bits, signed=True)
    if not _keys(claim, _PARAMETERS):
        raise ValueError("invalid binomial parameter fields")
    for name in _PARAMETERS:
        _integer(claim[name], max_integer_bits)


def _source(lift, work):
    if not isinstance(lift, LiftedProduct):
        raise TypeError("binomial distance requires a LiftedProduct")
    if lift.a.shape != (1, 1) or lift.b.shape != (1, 1) or len(lift.a.orders) != 1:
        raise _Unsupported("requires two scalar seeds over one cyclic factor")
    supports = (lift.a.rows[0][0].terms, lift.b.rows[0][0].terms)
    if any(len(terms) != 2 for terms in supports):
        raise _Unsupported("each binary seed must contain exactly two distinct exponents")
    order, = lift.a.orders
    bits = work.limits.max_integer_bits
    _integer(order, bits)
    # Every exact result includes n=2*order. Refuse before any fingerprinting.
    if order.bit_length()+1 > bits:
        raise WorkLimitExceeded("physical length exceeds max_integer_bits")
    steps = []
    for terms in supports:
        for term in terms:
            _integer(term[0], bits)
        a, b = sorted(term[0] for term in terms)
        steps.append(b-a)
    work.charge()
    return order, *steps, fingerprint(lift)


def _claim(order, components, distance):
    return {"n": 2*order, "k": 2*components, "rank_x": order-components,
            "rank_z": order-components, "d_x": distance, "d_z": distance, "distance": distance}


def _report(schema, work):
    return {"schema": schema, "status": None, "source": None, **dict.fromkeys(_PARAMETERS),
            "reason": None, "limits": asdict(work.limits), "steps": 0}


def certify_binomial_distance(lift, *, limits=BinomialLimits()):
    """Construct a source-bound certificate without materializing physical checks."""
    work = _Work(limits)
    out = {**_report("qeclang.binomial_distance_producer.v1", work), "certificate": None}
    try:
        order, p, q, out["source"] = _source(lift, work)
        g, basis = lattice.reduced_kernel_basis(order, p, q, work)
        d = lattice.checked_basis_distance(order, p, q, g, basis, work)
        claim = _claim(order, g, d)
        certificate = {"schema": SCHEMA, "source": out["source"], "basis": [list(v) for v in basis], "claim": claim.copy()}
        work.charge()
        validate_binomial_certificate(certificate, max_integer_bits=limits.max_integer_bits)
        work.charge()
        out.update(status="exact", certificate=certificate, **claim)
    except _Unsupported as error:
        out.update(status="unsupported", reason=str(error))
    except WorkLimitExceeded as error:
        out.update(status="budget_exhausted", reason=str(error))
    out["steps"] = work.steps
    return out


def check_binomial_distance(lift, certificate, *, limits=BinomialLimits()):
    """Check the period lattice, rank and exact sector distances using the supplied basis."""
    work = _Work(limits)
    out = _report("qeclang.binomial_distance_inspection.v1", work)
    try:
        order, p, q, out["source"] = _source(lift, work)
        work.charge()
        validate_binomial_certificate(certificate, max_integer_bits=limits.max_integer_bits)
        if certificate["source"] != out["source"]:
            raise ValueError("binomial certificate binds a different construction")
        components = lattice.gcd_pair(lattice.gcd_pair(order, p, work), q, work)
        distance = lattice.checked_basis_distance(order, p, q, components, certificate["basis"], work)
        claim = _claim(order, components, distance)
        work.charge()
        if certificate["claim"] != claim:
            raise ValueError("reported binomial parameters disagree with the checked period lattice")
        out.update(status="checked", **claim)
    except _Unsupported as error:
        out.update(status="unsupported", reason=str(error))
    except WorkLimitExceeded as error:
        out.update(status="budget_exhausted", reason=str(error))
    except ValueError as error:
        out.update(status="invalid_record", reason=str(error))
    out["steps"] = work.steps
    return out


__all__ = ["BinomialLimits", "certify_binomial_distance", "check_binomial_distance",
           "validate_binomial_certificate"]
