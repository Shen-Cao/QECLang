"""Reusable, immutable source admission for sparse binomial residual evaluations."""
from dataclasses import InitVar, asdict, dataclass, field
import json

from qeclang.algebra.polynomial import WorkLimitExceeded
from qeclang.constructions.records import canonical_json
from ..binomial_distance import _PARAMETERS, validate_binomial_certificate
from . import producer
from .cochain import PhysicalGeometry
from .producer import BinomialResidualLimits
from .section import Section

FACTS_SCHEMA = "qeclang.prepared_residual_facts.v1"
_ADMITTED = object()


def _certificate_snapshot(record, bits):
    """Copy fixed-arity evidence before checking the private snapshot mathematically."""
    validate_binomial_certificate(record, max_integer_bits=bits)
    basis = record["basis"]
    return {"schema": record["schema"], "source": record["source"],
            "basis": [[basis[i][0], basis[i][1]] for i in range(2)],
            "claim": {key: record["claim"][key] for key in _PARAMETERS}}


@dataclass(frozen=True, slots=True, eq=False)
class PreparedBinomialResidual:
    """Verified fixed source and canonical section shared by independent shots.

    Construct through prepare_binomial_residual. The context does not retain
    a caller-owned proof, a mutable Pauli or an inter-shot vertex cache.
    """
    _admission: InitVar[object]
    source: str
    n: int
    limits: BinomialResidualLimits
    preparation_steps: int
    _geometry: PhysicalGeometry = field(repr=False)
    _section: Section = field(repr=False)
    _proof_json: str = field(repr=False)

    def __post_init__(self, _admission):
        if _admission is not _ADMITTED:
            raise TypeError("construct a context with prepare_binomial_residual")

    @property
    def basis(self):
        return self._section.basis

    @property
    def distance_certificate(self):
        """A fresh JSON record for constructing a detachable receipt."""
        return json.loads(self._proof_json)

    @property
    def preparation_usage(self):
        return producer._usage(self.preparation_steps)

    def classify(self, error, *, correction=None, limits=None):
        """Classify one shot with its own sparse input and coordinate budgets.

        A supplied policy must admit the source's physical width and factor
        count. No arithmetic preparation steps are spent a second time. Each
        result owns its output arrays and reports its actual shot usage.
        """
        limits = self.limits if limits is None else limits
        if not isinstance(limits, BinomialResidualLimits):
            raise TypeError("expected BinomialResidualLimits")
        work = producer._Work(limits)
        out = {"schema": FACTS_SCHEMA, "status": "invalid_record", "reason": None, "source": self.source,
               "basis": None, "weight": None, "syndrome": None, "classification": None,
               "logical_components": None, "limits": asdict(limits), "usage": work.used}
        try:
            words = (error,) if correction is None else (error, correction)
            producer._admit_layout(words, work)
            if len(self._geometry.orders) > limits.max_factors:
                raise WorkLimitExceeded("prepared source exceeds max_factors")
            if self.n.bit_length() > limits.max_integer_bits:
                raise WorkLimitExceeded("prepared physical length exceeds max_integer_bits")
            errors = producer._residual_supports(words, self.n, work)
            facts = producer._classify(self._geometry, self._section, errors, work)
            out.update(status="checked", **facts)
        except WorkLimitExceeded as exc:
            out.update(status="budget_exhausted", reason=str(exc))
        except ValueError as exc:
            out["reason"] = str(exc)
        return out


@dataclass(frozen=True, slots=True)
class ResidualPreparation:
    """Preparation status and measured shared work, including committed work on refusal."""
    status: str
    reason: str | None
    source: str | None
    context: PreparedBinomialResidual | None
    _steps: int = field(repr=False)

    @property
    def usage(self):
        return producer._usage(self._steps)


def prepare_binomial_residual(lift, distance_certificate, *, limits=BinomialResidualLimits()):
    """Verify a source once and prepare its immutable geometry and section.

    Invalid evidence is admitted only by the distance reader's bounded source
    and wire checks. Oversized untrusted fields are never copied. Successful
    preparation records actual arithmetic work separately from all later shots.
    """
    if not isinstance(limits, BinomialResidualLimits):
        raise TypeError("expected BinomialResidualLimits")
    work = producer._Work(limits)
    try:
        snapshot = _certificate_snapshot(distance_certificate, limits.max_integer_bits)
    except (ValueError, WorkLimitExceeded, IndexError, KeyError, TypeError):
        # Preserve source refusal precedence for an unsupported or over-budget
        # construction even when its supplied evidence is malformed.
        snapshot = None
    review = producer._distance_review(lift, distance_certificate if snapshot is None else snapshot, work)
    if review["status"] != "checked":
        return ResidualPreparation(review["status"], review["reason"], review["source"], None, work.used["steps"])
    if snapshot is None:
        return ResidualPreparation("invalid_record", "certificate changed during admission",
                                   review["source"], None, work.used["steps"])
    try:
        geometry, section = producer._prepare_geometry(lift, review["n"], work)
    except WorkLimitExceeded as exc:
        return ResidualPreparation("budget_exhausted", str(exc), review["source"], None, work.used["steps"])
    context = PreparedBinomialResidual(_ADMITTED, review["source"], review["n"], limits, work.used["steps"],
                                       geometry, section, canonical_json(snapshot))
    return ResidualPreparation("prepared", None, review["source"], context, work.used["steps"])


__all__ = ["PreparedBinomialResidual", "ResidualPreparation", "prepare_binomial_residual", "FACTS_SCHEMA"]
