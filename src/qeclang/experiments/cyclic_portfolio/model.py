"""Separate production, execution and scientific reader limits for cyclic portfolios."""
from dataclasses import dataclass, field

from qeclang.workflow import CyclicExecutionLimits, CyclicInspectionLimits, ProgramLimits
from .physical import PhysicalLimits


SCHEMA = "qeclang.cyclic_portfolio.v1"
INSPECTION = "qeclang.cyclic_portfolio_inspection.v1"
FACTS = ("source", "n", "k", "rank_x", "rank_z", "lower_bound", "upper_bound", "distance")
DEFAULT_INSPECTION = CyclicInspectionLimits(max_exclusion_verify_steps=20_000_000)


@dataclass(frozen=True, slots=True)
class CyclicPortfolioLimits:
    """One cumulative production allowance plus separate workflow verification ceilings.

    Units add the native operation counters of each stage. They do not measure
    bit complexity, elapsed time, JSON processing, hashing or Python overhead.
    """
    max_steps: int = 15_000_000
    max_orbit_work: int = 2_000_000
    max_span: int = 6
    max_layer_steps: int = 2_000_000
    max_probes: int = 8
    physical: PhysicalLimits = field(default_factory=PhysicalLimits)
    execution: CyclicExecutionLimits = field(default_factory=lambda: CyclicExecutionLimits(
        max_exclusion_verify_steps=20_000_000))
    program: ProgramLimits = field(default_factory=ProgramLimits)

    def __post_init__(self):
        for name in ("max_steps", "max_orbit_work", "max_span", "max_layer_steps", "max_probes"):
            amount = getattr(self, name)
            if type(amount) is not int or not 0 <= amount < 2**63:
                raise ValueError(f"{name} must be a nonnegative bounded integer")
        if self.max_span > 16 or self.max_probes > 8:
            raise ValueError("portfolio admits span at most 16 and at most eight coordinate probes")
        if (not isinstance(self.physical, PhysicalLimits) or not isinstance(self.execution, CyclicExecutionLimits)
                or not isinstance(self.program, ProgramLimits)):
            raise TypeError("invalid cyclic portfolio policies")


class Production:
    def __init__(self, limits):
        if not isinstance(limits, CyclicPortfolioLimits):
            raise TypeError("expected CyclicPortfolioLimits")
        self.limits = limits
        self.steps = 0
        self.attempts = []

    @property
    def remaining(self):
        return self.limits.max_steps - self.steps

    def record(self, method, status, steps, reason=None, **detail):
        if type(steps) is not int or not 0 <= steps <= self.remaining:
            raise ArithmeticError(f"{method} exceeded the cumulative production allowance")
        self.steps += steps
        self.attempts.append(dict(method=method, status=status, steps=steps, reason=reason, **detail))


def empty():
    return dict.fromkeys((*FACTS, "claim_node"))
