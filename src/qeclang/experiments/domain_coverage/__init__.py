"""Distance distributions and maxima from checked affine covers of cyclic domains."""
from .check import check_domain_coverage
from .model import CoverageLimits, CoverageReaderLimits
from .producer import evaluate_domain_coverage

__all__ = ["CoverageLimits", "CoverageReaderLimits", "evaluate_domain_coverage", "check_domain_coverage"]
