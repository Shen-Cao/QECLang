"""Exact logical dimension spectra for sparse scalar cyclic lifted products."""
from .model import CyclicRateSpec, RateLimits
from .evidence import certify_cyclic_rate, check_cyclic_rate

__all__ = ["CyclicRateSpec", "RateLimits", "certify_cyclic_rate", "check_cyclic_rate"]
