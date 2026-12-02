"""Aggregate limits for scalar cyclic distance certificates."""
from dataclasses import dataclass, field

from ..trellis import CosetTrellisLimits

SCHEMA = "qeclang.cyclic_code_distance.v1"


@dataclass(frozen=True, slots=True)
class CyclicDistanceLimits:
    """Cumulative search and proof budgets, with per-orbit trellis limits.

    max_candidates counts integer labels examined, including non-minima.
    max_orbit_steps counts applications of the simultaneous cyclic shift.
    max_record_bytes bounds the sum of the canonical JSON sizes of retained
    orbit rows. The shared chart, metadata, upper witness and Python object
    overhead are outside this byte count. Metric and traceback entry limits
    apply per search; state initialization is charged again on each use.
    """
    trellis: CosetTrellisLimits = field(default_factory=CosetTrellisLimits)
    max_candidates: int = 100_000
    max_orbit_steps: int = 1_000_000
    max_orbits: int = 1024
    max_algebra_steps: int = 10_000_000
    max_transitions: int = 10_000_000
    max_state_visits: int = 10_000_000
    max_record_bytes: int = 16_000_000

    def __post_init__(self):
        if not isinstance(self.trellis, CosetTrellisLimits):
            raise TypeError("expected CosetTrellisLimits")
        for name in ("max_candidates", "max_orbit_steps", "max_orbits", "max_algebra_steps",
                     "max_transitions", "max_state_visits", "max_record_bytes"):
            value = getattr(self, name)
            if type(value) is not int or not 0 <= value < 2**63:
                raise ValueError(f"{name} must be a nonnegative bounded integer")
