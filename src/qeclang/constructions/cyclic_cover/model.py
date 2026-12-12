"""Resource policies for an explicit prefix of indexed cyclic constructions."""
from dataclasses import asdict, dataclass, field

from ..cyclic_affine import AffineLimits
from ..cyclic_domain import CyclicDivisorSpec, DivisorLimits


SCHEMA = "qeclang.cyclic_affine_cover.v1"
INSPECTION = "qeclang.cyclic_affine_cover_inspection.v1"


@dataclass(frozen=True, slots=True)
class CoverLimits:
    """Bound the count, number of images and representatives, actions and rank checks."""
    domain: DivisorLimits = field(default_factory=DivisorLimits)
    affine: AffineLimits = field(default_factory=lambda: AffineLimits(max_steps=10_000_000))
    max_members: int = 4096
    max_groups: int = 256
    max_rank_steps: int = 10_000_000

    def __post_init__(self):
        if not isinstance(self.domain, DivisorLimits) or not isinstance(self.affine, AffineLimits):
            raise TypeError("expected DivisorLimits and AffineLimits")
        for name in ("max_members", "max_groups", "max_rank_steps"):
            value = getattr(self, name)
            if type(value) is not int or not 0 <= value < 2**63:
                raise ValueError(f"{name} must be a bounded nonnegative integer")


def report(spec, limits, *, inspect=False):
    if not isinstance(spec, CyclicDivisorSpec) or not isinstance(limits, CoverLimits):
        raise TypeError("expected CyclicDivisorSpec and CoverLimits")
    out = dict(schema=INSPECTION if inspect else SCHEMA, spec=spec.to_dict(),
               status="invalid_record", size=None, covered=0, complete=False,
               limits=asdict(limits), reason=None,
               usage=dict(index_steps=0, affine_steps=0, rank_steps=0, distinct_supports=0))
    if inspect:
        out.update(result_status=None, group_count=None)
    else:
        out.update(count=None, groups=[])
    return out
