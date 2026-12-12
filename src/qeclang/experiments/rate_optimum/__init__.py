"""Distance optimality certificates at a specified minimum logical dimension."""
from .model import RateOptimumLimits
from .proof import certify_rate_optimum, check_rate_optimum

__all__ = ["RateOptimumLimits", "certify_rate_optimum", "check_rate_optimum"]
