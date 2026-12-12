"""Affine partitions of indexed scalar cyclic domains and direct image checks."""
from .model import CoverLimits
from .producer import cover_cyclic_domain
from .check import check_cyclic_cover

__all__ = ["CoverLimits", "cover_cyclic_domain", "check_cyclic_cover"]
