"""Policies and result envelopes for affine transport over an indexed cyclic domain."""
from dataclasses import asdict, dataclass, field

from qeclang.analysis.divisor_bound import DivisorBoundLimits
from qeclang.constructions.cyclic_cover.model import CoverLimits
from qeclang.constructions.cyclic_domain import CyclicDivisorSpec
from qeclang.workflow import CyclicInspectionLimits, ProgramLimits
from qeclang.workflow.json_input import JSONLimits
from ..cyclic_portfolio import DEFAULT_INSPECTION, CyclicPortfolioLimits

SCHEMA = "qeclang.cyclic_domain_coverage.v1"
INSPECTION = "qeclang.cyclic_domain_coverage_inspection.v1"
FACTS = ("size", "covered", "complete", "group_count", "evaluated_groups", "exact_members",
         "bounded_members", "zero_members", "unassessed_members", "histogram", "lower_bound",
         "upper_bound", "maximum", "best_index", "best_source")


def _count(value, name):
    if type(value) is not int or not 0 <= value < 2**63:
        raise ValueError(f"{name} must be a bounded nonnegative integer")


@dataclass(frozen=True, slots=True)
class CoverageReaderLimits:
    """Independent cover, common ceiling, and cumulative assessment inspection caps."""
    cover: CoverLimits = field(default_factory=CoverLimits)
    bound: DivisorBoundLimits = field(default_factory=DivisorBoundLimits)
    inspection: CyclicInspectionLimits = DEFAULT_INSPECTION
    program: ProgramLimits = field(default_factory=ProgramLimits)
    wire: JSONLimits = field(default_factory=lambda: JSONLimits(
        max_bytes=64_000_000, max_payload_items=12_000_000, max_payload_depth=96, max_integer_bits=4096))
    max_evaluations: int = 256

    def __post_init__(self):
        _count(self.max_evaluations, "max_evaluations")
        if (not isinstance(self.cover, CoverLimits) or not isinstance(self.bound, DivisorBoundLimits)
                or not isinstance(self.inspection, CyclicInspectionLimits)
                or not isinstance(self.program, ProgramLimits) or not isinstance(self.wire, JSONLimits)):
            raise TypeError("invalid coverage reader policies")


@dataclass(frozen=True, slots=True)
class CoverageLimits:
    """Limit production attempts independently of mathematical verification."""
    cover: CoverLimits = field(default_factory=CoverLimits)
    portfolio: CyclicPortfolioLimits = field(default_factory=lambda: CyclicPortfolioLimits(max_steps=2_000_000))
    bound: DivisorBoundLimits = field(default_factory=DivisorBoundLimits)
    max_evaluations: int = 64
    max_total_steps: int = 10_000_000
    reader: CoverageReaderLimits = field(default_factory=CoverageReaderLimits)

    def __post_init__(self):
        _count(self.max_evaluations, "max_evaluations")
        _count(self.max_total_steps, "max_total_steps")
        if (not isinstance(self.cover, CoverLimits) or not isinstance(self.portfolio, CyclicPortfolioLimits)
                or not isinstance(self.bound, DivisorBoundLimits) or not isinstance(self.reader, CoverageReaderLimits)):
            raise TypeError("invalid coverage production policies")


def report(spec, limits, *, inspect=False):
    if not isinstance(spec, CyclicDivisorSpec) or not isinstance(
            limits, CoverageReaderLimits if inspect else CoverageLimits):
        raise TypeError("invalid domain or coverage limits")
    out = dict(schema=INSPECTION if inspect else SCHEMA, spec=spec.to_dict(), status="invalid_record",
               reason=None, reader_usage={"cover": {}, "bound_steps": 0, "workflow": {}},
               **dict.fromkeys(FACTS))
    if inspect:
        out.update(result_status=None)
    else:
        out.update(cover=None, bound=None, assessments=[], production_steps=0, limits=asdict(limits))
    return out
