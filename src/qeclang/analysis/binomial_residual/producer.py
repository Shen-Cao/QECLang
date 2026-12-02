"""Sparse binomial CSS residuals in a canonical componentwise homology basis."""
from copy import deepcopy
from dataclasses import asdict, dataclass

from qeclang.algebra.polynomial import WorkLimitExceeded
from ..binomial_distance import BinomialLimits, check_binomial_distance
from .cochain import SECTORS, PhysicalGeometry, logical_components, raw_syndrome
from .section import prepare_section

SCHEMA = "qeclang.binomial_residual.v1"
PAULI_SCHEMA = "qeclang.sparse_pauli.v1"


@dataclass(frozen=True, slots=True)
class BinomialResidualLimits:
    """Budgets for structural admission, source preparation and sparse edges.

    The input cap counts all X and Z entries, including duplicates across Paulis
    or sectors. A coordinate unit processes one factor for a residual edge's
    syndrome, its closed-chain contribution, or a newly located vertex. Each
    of those operations costs r units on a product of r cyclic factors.
    Source and prefix-Hermite arithmetic draw on max_steps. Input ordering,
    hash-table operations, sorting and integer bit cost are outside those counts.
    """
    max_integer_bits: int = 4096
    max_factors: int = 16
    max_steps: int = 100_000
    max_input_sites: int = 100_000
    max_coordinate_steps: int = 1_000_000

    def __post_init__(self):
        BinomialLimits(self.max_integer_bits, self.max_steps, self.max_factors)
        for name in ("max_input_sites", "max_coordinate_steps"):
            if type(getattr(self, name)) is not int or not 0 <= getattr(self, name) < 2**63:
                raise ValueError(f"{name} must be a nonnegative bounded integer")


def _usage(steps=0):
    return dict(steps=steps, input_sites=0, residual_sites=0, coordinate_steps=0, located_vertices=0)


class _Work:
    def __init__(self, limits):
        self.limits = limits
        self.used = _usage()

    def charge(self):
        if self.used["steps"] >= self.limits.max_steps:
            raise WorkLimitExceeded("residual preparation exceeds max_steps")
        self.used["steps"] += 1

    def coordinates(self, arity):
        if arity > self.limits.max_coordinate_steps-self.used["coordinate_steps"]:
            raise WorkLimitExceeded("residual coordinate work exceeds max_coordinate_steps")
        self.used["coordinate_steps"] += arity


def _admit_layout(words, work):
    total = 0
    for word in words:
        if (type(word) is not dict or len(word) != 3 or word.get("schema") != PAULI_SCHEMA
                or any(type(word.get(s)) is not list for s in SECTORS)):
            raise ValueError("expected a sparse Pauli with X and Z support arrays")
        total += len(word["x"])+len(word["z"])
    if total > work.limits.max_input_sites:
        raise WorkLimitExceeded("input Pauli supports exceed max_input_sites")
    work.used["input_sites"] = total


def _validate_sites(words, n, bits):
    for word in words:
        for sector in SECTORS:
            previous = -1
            for site in word[sector]:
                if type(site) is not int:
                    raise ValueError("expected integer physical site indices")
                if site.bit_length() > bits:
                    raise WorkLimitExceeded("physical site exceeds max_integer_bits")
                if not previous < site < n:
                    raise ValueError("physical sites must be distinct, sorted and in range")
                previous = site


def _xor(left, right):
    i = j = 0
    result = []
    while i < len(left) and j < len(right):
        if left[i] < right[j]:
            result.append(left[i])
            i += 1
        elif right[j] < left[i]:
            result.append(right[j])
            j += 1
        else:
            i += 1
            j += 1
    result.extend(left[i:])
    result.extend(right[j:])
    return result


def _distance_review(lift, certificate, work):
    limits = work.limits
    policy = BinomialLimits(limits.max_integer_bits, limits.max_steps, limits.max_factors)
    review = check_binomial_distance(lift, certificate, limits=policy)
    work.used["steps"] = review["steps"]
    return review


def _residual_supports(words, n, work):
    _validate_sites(words, n, work.limits.max_integer_bits)
    errors = {s: words[0][s] if len(words) == 1 else _xor(words[0][s], words[1][s]) for s in SECTORS}
    work.used["residual_sites"] = len(errors["x"]) + len(errors["z"])
    return errors


def _prepare_geometry(lift, n, work):
    geometry = PhysicalGeometry.from_lift(lift, n//2, work)
    return geometry, prepare_section(geometry.orders, geometry.p, geometry.q, work)


def _classify(geometry, section, errors, work):
    syndrome = raw_syndrome(geometry, errors, work)
    components = None
    classification = "detectable"
    if not any(syndrome.values()):
        components = logical_components(geometry, section, errors, work)
        classification = "logical" if components else "stabilizer"
    return dict(basis=[list(v) for v in section.basis], weight=len(set(errors["x"]).union(errors["z"])),
                syndrome=syndrome, classification=classification, logical_components=components)


def classify_binomial_residual(lift, distance_certificate, error, *, correction=None, limits=BinomialResidualLimits()):
    """Check a sparse Pauli residual and classify its closed homology components.

    Syndrome lists identify original Hx and Hz rows. Coordinates of closed
    primal Z and dual X cycles use the unique column-Hermite basis of their
    period lattice. Component IDs use the least mixed-radix coset anchors.
    """
    if not isinstance(limits, BinomialResidualLimits):
        raise TypeError("expected BinomialResidualLimits")
    work = _Work(limits)
    result = {"schema": SCHEMA, "status": "invalid_record", "reason": None, "source": None,
              "distance_certificate": None, "error": None, "correction": None, "basis": None, "weight": None,
              "syndrome": None, "classification": None, "logical_components": None,
              "usage": work.used, "limits": asdict(limits)}
    try:
        words = (error,) if correction is None else (error, correction)
        _admit_layout(words, work)
        review = _distance_review(lift, distance_certificate, work)
        result["source"] = review["source"]
        if review["status"] != "checked":
            return {**result, "status": review["status"], "reason": review["reason"]}
        errors = _residual_supports(words, review["n"], work)
        geometry, section = _prepare_geometry(lift, review["n"], work)
        facts = _classify(geometry, section, errors, work)
        result.update(status="checked", distance_certificate=deepcopy(distance_certificate),
                      error=deepcopy(error), correction=deepcopy(correction), **facts)
    except WorkLimitExceeded as exc:
        result.update(status="budget_exhausted", reason=str(exc))
    except ValueError as exc:
        result["reason"] = str(exc)
    return result
