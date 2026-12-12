"""Cumulative limits for a proof covering a fixed-weight minimum-rate family."""
from dataclasses import dataclass, field, replace

from qeclang.constructions.cyclic_rate import CyclicRateSpec
from qeclang.workflow.json_input import JSONLimits
from ..domain_coverage import CoverageReaderLimits
from ..rate_screen import RateScreenLimits


SCHEMA = "qeclang.cyclic_rate_optimum.v1"
INSPECTION = "qeclang.cyclic_rate_optimum_inspection.v1"
FACTS = ("target", "verdict", "lower_bound", "upper_bound", "maximum", "best_index",
         "best_group", "best_source", "positive_anchored_pairs", "positive_pairs",
         "remaining_anchored_pairs", "remaining_pairs", "groups", "dimension_bounds",
         "attaining_anchored_pairs", "attaining_pairs")


def _domain_policy():
    base = CoverageReaderLimits()
    cover = replace(base.cover, max_members=50_000, max_groups=1024, max_rank_steps=20_000_000)
    inspection = replace(base.inspection, max_certificates=4096, max_relation_checks=4096,
                         max_exclusion_verify_steps=200_000_000, max_lift_comparison_units=5_000_000)
    return replace(base, cover=cover, inspection=inspection, max_evaluations=512)


@dataclass(frozen=True, slots=True)
class RateOptimumLimits:
    """Screen verification has its own allowance. All additional proofs share coverage limits."""
    screen: RateScreenLimits = field(default_factory=RateScreenLimits)
    coverage: CoverageReaderLimits = field(default_factory=_domain_policy)
    max_evidence: int = 64
    wire: JSONLimits = field(default_factory=lambda: JSONLimits(
        max_bytes=128_000_000, max_payload_items=32_000_000, max_payload_depth=112, max_integer_bits=4096))

    def __post_init__(self):
        if (not isinstance(self.screen, RateScreenLimits) or not isinstance(self.coverage, CoverageReaderLimits)
                or not isinstance(self.wire, JSONLimits)):
            raise TypeError("expected rate screen, coverage and wire policies")
        if type(self.max_evidence) is not int or not 0 <= self.max_evidence < 2**63:
            raise ValueError("max_evidence must be a nonnegative bounded integer")


def report(spec, limits, *, inspect=False):
    if not isinstance(spec, CyclicRateSpec) or not isinstance(limits, RateOptimumLimits):
        raise TypeError("expected CyclicRateSpec and RateOptimumLimits")
    usage = dict(screen={}, workflow={}, members=0, groups=0, evaluations=0, index_steps=0,
                 rank_steps=0, chart_steps=0, affine_steps=0, bound_steps=0, class_steps=0)
    out = dict(schema=INSPECTION if inspect else SCHEMA, status="invalid_record", reason=None,
               spec=spec.to_dict(), reader_usage=usage, **dict.fromkeys(FACTS))
    if inspect:
        out["result_status"] = None
    else:
        out.update(screen=None, evidence=None)
    return out
