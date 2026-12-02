"""Physical witness export from the winner of a cyclic distance calculation."""
from dataclasses import replace

from ..trellis.materialize import _materialize
from .evidence import admit_distance_winner
from .model import CyclicDistanceLimits


def materialize_cyclic_distance_witness(lift, receipt, *, limits=CyclicDistanceLimits()):
    """Check the nonzero winning Z class and realize its upper bound on the original sites."""
    if not isinstance(limits, CyclicDistanceLimits):
        raise TypeError("expected CyclicDistanceLimits")
    quotient = limits.trellis.quotient
    policy = replace(quotient, max_steps=min(quotient.max_steps, limits.max_algebra_steps))
    return _materialize(lift, receipt, limits, policy, admit_distance_winner)
