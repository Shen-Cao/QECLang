"""Prepare a source-bound Euler verifier once and inspect independent residual jobs."""
from dataclasses import asdict, dataclass
import json

from qeclang.algebra.polynomial import WorkLimitExceeded
from qeclang.constructions import LiftedProduct
from ..binomial_distance import BinomialLimits, check_binomial_distance
from . import BinomialResidualLimits
from .check import _EulerGeometry, _Reader, _case_facts, _residuals, _same, _words
from .euler_check import EulerChart, prepare_chart
from .prepared import _certificate_snapshot


FACT_FIELDS = ("weight", "syndrome", "classification", "logical_components")


@dataclass(frozen=True, init=False, slots=True)
class PreparedResidualReader:
    """Immutable checked geometry; each call owns its own graphs and reader ledger."""
    source: str
    limits: BinomialResidualLimits
    preparation_steps: int
    cochain_setup_steps: int
    _certificate: str
    _geometry: _EulerGeometry
    _chart: EulerChart

    def __new__(cls, *args, **kwargs):
        raise TypeError("use prepare_binomial_residual_reader to verify a source")

    @property
    def n(self):
        return 2*self._geometry.volume

    @property
    def basis(self):
        return self._geometry.basis

    @property
    def distance_certificate(self):
        return json.loads(self._certificate)

    @property
    def preparation_usage(self):
        return dict(steps=self.preparation_steps, input_sites=0, residual_sites=0,
                    coordinate_steps=0, located_vertices=0)

    def check(self, error, expected_facts, *, correction=None, limits=None):
        """Verify four compact result fields against independently supplied inputs.

        Row caps govern this call. Structural setup was paid during preparation.
        The original input width and factor count must still fit the row's policy.
        """
        policy = self.limits if limits is None else limits
        if not isinstance(policy, BinomialResidualLimits):
            raise TypeError("expected BinomialResidualLimits")
        work = _Reader(policy)
        result = dict(schema="qeclang.prepared_residual_inspection.v1", status="invalid_record", reason=None,
                      source=None, basis=None, **dict.fromkeys(FACT_FIELDS), usage=work.usage, limits=asdict(policy))
        try:
            if self.n.bit_length() > policy.max_integer_bits or len(self._geometry.orders) > policy.max_factors:
                raise WorkLimitExceeded("prepared source exceeds the caller's width or factor limit")
            if (type(expected_facts) is not dict or len(expected_facts) != len(FACT_FIELDS)
                    or not all(key in expected_facts for key in FACT_FIELDS)):
                raise ValueError("compact residual result requires exactly four scientific fields")
            words = _words(error, correction, work)
            residuals = _residuals(words, self._geometry.volume, work)
            facts = _case_facts(self._geometry, residuals, work, chart=self._chart)
            for key in FACT_FIELDS:
                if not _same(expected_facts[key], facts[key]):
                    raise ValueError(f"stored residual {key} differs from its independent physical check")
            result.update(status="checked", source=self.source, **facts)
        except WorkLimitExceeded as exc:
            result.update(status="budget_exhausted", reason=str(exc))
        except (TypeError, ValueError, KeyError) as exc:
            result.update(reason=str(exc))
        return result


@dataclass(frozen=True, slots=True)
class ReaderPreparation:
    status: str
    reason: str | None
    source: str | None
    context: PreparedResidualReader | None
    _usage: tuple

    @property
    def usage(self):
        return dict(self._usage)


def prepare_binomial_residual_reader(lift, certificate, *, limits=BinomialResidualLimits()):
    """Check one proof and derive a reusable independent Euler coordinate chart."""
    if not isinstance(lift, LiftedProduct) or not isinstance(limits, BinomialResidualLimits):
        raise TypeError("expected a LiftedProduct and BinomialResidualLimits")
    work = _Reader(limits)
    ctx = source = None
    policy = BinomialLimits(max_integer_bits=limits.max_integer_bits,
                            max_factors=limits.max_factors, max_steps=limits.max_steps)
    try:
        snapshot = _certificate_snapshot(certificate, limits.max_integer_bits)
    except (ValueError, TypeError, KeyError, IndexError, WorkLimitExceeded):
        snapshot = None
    review = check_binomial_distance(lift, certificate if snapshot is None else snapshot, limits=policy)
    work.usage["steps"] = review["steps"]
    status, reason = review["status"], review["reason"]
    if status == "checked":
        try:
            if snapshot is None:
                raise ValueError("certificate changed during admission")
            geometry = _EulerGeometry.from_checked_certificate(lift, snapshot, review, work)
            chart = prepare_chart(geometry.orders, geometry.a, geometry.b, geometry.basis, geometry.components, work)
            encoded = json.dumps(snapshot, sort_keys=True, separators=(",", ":"), allow_nan=False)
            source = review["source"]
            ctx = object.__new__(PreparedResidualReader)
            # The native producer visits each factor once between the same
            # distance check and section compilation. Reuse their measured costs.
            cochain_steps = review["steps"] + len(geometry.orders) + chart.section_steps
            for key, value in (("source", source), ("limits", limits), ("_geometry", geometry),
                               ("_chart", chart), ("_certificate", encoded), ("preparation_steps", work.usage["steps"]),
                               ("cochain_setup_steps", cochain_steps)):
                object.__setattr__(ctx, key, value)
            status, reason = "prepared", None
        except WorkLimitExceeded as exc:
            status, reason = "budget_exhausted", str(exc)
        except (ValueError, TypeError, KeyError) as exc:
            status, reason = "invalid_record", str(exc)
    return ReaderPreparation(status, reason, source, ctx, tuple(work.usage.items()))


__all__ = ["PreparedResidualReader", "ReaderPreparation", "prepare_binomial_residual_reader"]
