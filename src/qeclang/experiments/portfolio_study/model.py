"""Portable study policies for verified symbolic and physical cyclic evidence."""
from dataclasses import asdict, dataclass, field

from qeclang.constructions.cyclic_affine import AffineLimits
from qeclang.constructions.records import canonical_json
from qeclang.workflow import CyclicExecutionLimits, CyclicInspectionLimits, ProgramLimits
from ..cyclic_portfolio import CyclicPortfolioLimits, PhysicalLimits

EVALUATOR = "cyclic-portfolio-representative.v1"


@dataclass(frozen=True)
class PortfolioStudyConfig:
    lift: int
    terms: int
    seed: int = 0
    strategy: str = "random"
    restart_interval: int = 10
    identity: str = "affine"
    max_trials: int = 10_000
    max_evaluations: int = 1_000
    max_total_steps: int = 15_000_000
    max_proposal_sites: int = 100_000
    max_storage_bytes: int = 128_000_000
    max_score_bytes: int = 8_000_000
    max_frontier: int = 100
    portfolio: CyclicPortfolioLimits = field(default_factory=CyclicPortfolioLimits)
    affine: AffineLimits = field(default_factory=AffineLimits)

    def __post_init__(self):
        for name in ("lift", "terms", "restart_interval", "max_trials", "max_evaluations",
                     "max_total_steps", "max_proposal_sites", "max_storage_bytes", "max_score_bytes",
                     "max_frontier"):
            value = getattr(self, name)
            if type(value) is not int or not 0 <= value < 2**63:
                raise ValueError(f"{name} must be a nonnegative SQLite integer")
        if type(self.seed) is not int or self.seed.bit_length() > 4096:
            raise ValueError("seed must be a portable integer")
        if not 1 <= self.lift <= self.max_proposal_sites or self.terms > self.lift:
            raise ValueError("lift/term count exceeds proposal domain")
        if self.restart_interval < 1 or self.strategy not in ("random", "mutate"):
            raise ValueError("invalid proposal strategy or restart interval")
        if self.identity not in ("description", "affine"):
            raise ValueError("identity must be description or affine")
        if not isinstance(self.portfolio, CyclicPortfolioLimits) or not isinstance(self.affine, AffineLimits):
            raise TypeError("expected CyclicPortfolioLimits and AffineLimits")


@dataclass(frozen=True)
class PortfolioReplayLimits:
    """Independent cumulative reader quotas with per-program JSON and shape limits."""
    max_trials: int = 1_000
    max_evaluations: int = 256
    max_input_bytes: int = 128_000_000
    max_proposal_sites: int = 1_000_000
    affine: AffineLimits = field(default_factory=lambda: AffineLimits(max_steps=10_000_000))
    inspection: CyclicInspectionLimits = field(default_factory=lambda: CyclicInspectionLimits(
        max_exclusion_verify_steps=20_000_000, max_certificates=2_048, max_relation_checks=2_048))
    program: ProgramLimits = field(default_factory=ProgramLimits)

    def __post_init__(self):
        for name in ("max_trials", "max_evaluations", "max_input_bytes", "max_proposal_sites"):
            value = getattr(self, name)
            if type(value) is not int or not 0 <= value < 2**63-1:
                raise ValueError(f"{name} must be a nonnegative bounded integer")
        if (not isinstance(self.affine, AffineLimits) or not isinstance(self.inspection, CyclicInspectionLimits)
                or not isinstance(self.program, ProgramLimits)):
            raise TypeError("expected independent affine, cyclic inspection and program policies")


def config_from_dict(value):
    if type(value) is not dict or type(value.get("portfolio")) is not dict:
        raise ValueError("invalid portfolio study configuration")
    settings = value["portfolio"]
    limits = CyclicPortfolioLimits(**{**settings, "physical": PhysicalLimits(**settings["physical"]),
                                     "execution": CyclicExecutionLimits(**settings["execution"]),
                                     "program": ProgramLimits(**settings["program"])})
    config = PortfolioStudyConfig(**{**value, "portfolio": limits, "affine": AffineLimits(**value["affine"])})
    if canonical_json(value) != canonical_json(asdict(config)):
        raise ValueError("incomplete or noncanonical portfolio study policy")
    return config
