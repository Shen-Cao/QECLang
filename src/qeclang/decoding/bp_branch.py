"""Try a bounded minimum-weight solve when normalized min-sum stalls."""
from dataclasses import dataclass

from qeclang.codes import CSSCode, SparseCSSCode
from .belief_propagation import BPDecoder, BPResult
from .branch import BranchDecoder, BranchResult


@dataclass(frozen=True)
class BPBranchResult:
    """A sector decision retaining the original BP result and any search outcome."""
    baseline: BPResult
    search: BranchResult | None

    @property
    def replaced(self) -> bool:
        if self.search is None or not self.search.success:
            return False
        return not self.baseline.success or self.search.weight < self.baseline.error.bit_count()

    @property
    def status(self) -> str:
        return "branch" if self.replaced else self.baseline.status

    @property
    def error(self) -> int | None:
        return self.search.error if self.replaced else self.baseline.error

    @property
    def success(self) -> bool:
        return self.replaced or self.baseline.success

    @property
    def iterations(self) -> int:
        return self.baseline.iterations


class BPBranchDecoder:
    """Refine an OSD0 correction or rescue a stalled binary BP decode.

    Keep a converged decision. After nonconvergence, try the original
    syndrome with exactly the deterministic prior bits pinned. Replace a
    valid OSD0 correction only on strict Hamming weight improvement. Ties,
    exclusions and node exhaustion retain the original decision.

    The search objective is Hamming weight, including with nonuniform soft
    priors. A lighter solution need not have greater probability or improve
    logical recovery. The optional OSD0 solve retains its own bit budget.
    """

    name = "binary_bp_branch"

    def __init__(self, checks, probabilities=0.1, *, max_weight, max_nodes=100_000, bound="packing",
                 max_bits=8_000_000, max_variables=4096, max_checks=4096, max_edges=100_000,
                 fallback="osd0", **bp_options):
        shape = dict(max_variables=max_variables, max_checks=max_checks, max_edges=max_edges)
        self.search = BranchDecoder(checks, max_weight=max_weight, max_nodes=max_nodes, max_bits=max_bits,
                                    bound=bound, **shape)
        self.bp = BPDecoder(checks, probabilities, fallback=fallback, **shape, **bp_options)
        self.fixed_mask = sum(1 << i for i, pin in enumerate(self.bp.prior_pins) if pin is not None)
        self.fixed_value = sum(1 << i for i, pin in enumerate(self.bp.prior_pins) if pin == 1)

    @property
    def configuration(self):
        return {"bp": self.bp.configuration, "branch": self.search.configuration,
                "policy": "after_nonconvergence_strict_weight_improvement"}

    def decode(self, syndrome: int) -> BPBranchResult:
        baseline = self.bp.decode(syndrome)
        candidate = None
        if baseline.status in ("not_converged", "osd0", "fallback_limit"):
            candidate = self.search.decode(syndrome, fixed_mask=self.fixed_mask, fixed_value=self.fixed_value)
        result = BPBranchResult(baseline, candidate)
        if result.success and (result.error & self.fixed_mask != self.fixed_value
                               or self.bp.checks.matvec(result.error) != syndrome):
            raise ArithmeticError("combined decoder violated a deterministic prior or syndrome equation")
        return result


@dataclass(frozen=True)
class CSSBPBranchResult:
    x: BPBranchResult
    z: BPBranchResult

    @property
    def success(self) -> bool:
        return self.x.success and self.z.success


class CSSBPBranchDecoder:
    """Independent X and Z component searches with the same per-sector limits."""

    name = "css_bp_branch"

    def __init__(self, code, x_probabilities=0.1, z_probabilities=0.1, **options):
        if not isinstance(code, (CSSCode, SparseCSSCode)):
            raise TypeError("CSSBPBranchDecoder requires a CSSCode or SparseCSSCode")
        self.code = code
        self.x = BPBranchDecoder(code.hz, x_probabilities, **options)
        self.z = BPBranchDecoder(code.hx, z_probabilities, **options)

    @property
    def configuration(self):
        return {"x": self.x.configuration, "z": self.z.configuration}

    def decode(self, sx: int, sz: int) -> CSSBPBranchResult:
        return CSSBPBranchResult(self.x.decode(sz), self.z.decode(sx))


__all__ = ["BPBranchDecoder", "BPBranchResult", "CSSBPBranchDecoder", "CSSBPBranchResult"]
