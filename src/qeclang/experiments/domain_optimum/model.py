"""Limits for independent proof composition and bounded search of a divisor domain."""
from dataclasses import dataclass, field

from qeclang.analysis.divisor_bound import DivisorBoundLimits
from qeclang.constructions.cyclic_domain import DivisorLimits
from qeclang.workflow import InspectionLimits, ProgramLimits
from qeclang.workflow.json_input import JSONLimits
from ..cyclic_portfolio import DEFAULT_INSPECTION, CyclicPortfolioLimits


SEARCH_SCHEMA = "qeclang.cyclic_domain_search.v1"


@dataclass(frozen=True, slots=True)
class OptimumReaderLimits:
    """Reader-chosen ceilings for one mathematical proof."""
    domain: DivisorLimits = field(default_factory=DivisorLimits)
    bound: DivisorBoundLimits = field(default_factory=DivisorBoundLimits)
    inspection: InspectionLimits = DEFAULT_INSPECTION
    program: ProgramLimits = field(default_factory=ProgramLimits)
    wire: JSONLimits = field(default_factory=lambda: JSONLimits(
        max_bytes=64_000_000, max_payload_items=12_000_000, max_integer_bits=4096, max_payload_depth=96))

    def __post_init__(self):
        if (not isinstance(self.domain, DivisorLimits) or not isinstance(self.bound, DivisorBoundLimits)
                or not isinstance(self.inspection, InspectionLimits) or not isinstance(self.program, ProgramLimits)
                or not isinstance(self.wire, JSONLimits)):
            raise TypeError("invalid domain proof reader policies")


@dataclass(frozen=True, slots=True)
class DomainSearchLimits:
    """Preparation and verification have separate policies from candidate production."""
    max_trials: int = 16
    max_total_steps: int = 1_000_000
    seed: int = 104729
    domain: DivisorLimits = field(default_factory=DivisorLimits)
    bound: DivisorBoundLimits = field(default_factory=DivisorBoundLimits)
    portfolio: CyclicPortfolioLimits = field(default_factory=lambda: CyclicPortfolioLimits(max_steps=150_000))
    reader: OptimumReaderLimits = field(default_factory=OptimumReaderLimits)

    def __post_init__(self):
        for name in ("max_trials", "max_total_steps"):
            if type(getattr(self, name)) is not int or not 0 <= getattr(self, name) < 2**63:
                raise ValueError(f"{name} must be a nonnegative bounded integer")
        if type(self.seed) is not int or self.seed.bit_length() > 4096:
            raise ValueError("seed must be a portable integer")
        if (not isinstance(self.domain, DivisorLimits) or not isinstance(self.bound, DivisorBoundLimits)
                or not isinstance(self.portfolio, CyclicPortfolioLimits)
                or not isinstance(self.reader, OptimumReaderLimits)):
            raise TypeError("invalid domain search policies")
