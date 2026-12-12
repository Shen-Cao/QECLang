"""Per-execution counters and shape limits for the serial workflow interpreter."""
from dataclasses import asdict, dataclass, fields


@dataclass(frozen=True)
class _CyclicWork:
    max_cyclic_algebra_steps: int = 10_000_000
    max_cyclic_transitions: int = 10_000_000
    max_cyclic_state_visits: int = 10_000_000
    max_cyclic_orbit_steps: int = 1_000_000


CYCLIC_COUNTERS = tuple(f.name.removeprefix("max_") for f in fields(_CyclicWork))


def cyclic_policy(program, limits, extended):
    """Extend only workflows with cyclic claims. Existing study policies remain byte-stable."""
    if not isinstance(limits, extended) and any(
            node.result_type in ("cyclic_chart", "cyclic_distance_claim") for node in program.nodes):
        return extended(**vars(limits))
    return limits


@dataclass(frozen=True)
class _MemoryWork:
    """Memory-pair work accumulated across a program and limits on each node."""
    max_memory_trials: int = 10_000
    max_memory_site_draws: int = 2_000_000
    max_memory_bp_work: int = 500_000_000
    max_memory_osd_work: int = 100_000_000
    max_memory_total_nodes: int = 10_000_000
    max_memory_validation_work: int = 1_000_000
    max_memory_iterations: int = 100
    max_memory_checks: int = 4096
    max_memory_edges: int = 100_000
    max_memory_frame_bits: int = 8_000_000
    max_memory_branch_bits: int = 8_000_000
    max_memory_osd_bits: int = 1_000_000
    max_memory_receipt_bytes: int = 131_072


MEMORY_OPTIONS = tuple(f.name.removeprefix("max_") for f in fields(_MemoryWork))
MEMORY_COUNTERS = ("memory_trials", "memory_site_draws", "memory_bp_work", "memory_osd_work",
                   "memory_total_nodes", "memory_validation_work")


def memory_policy(program, limits, extended):
    """Extend limits only when the program includes a memory experiment."""
    if not isinstance(limits, extended) and any(node.result_type == "memory_pair" for node in program.nodes):
        return extended(**vars(limits))
    return limits


@dataclass(frozen=True)
class ExecutionLimits:
    max_candidates: int = 100_000
    max_optional_checks: int = 256
    max_transports: int = 256
    max_witness_imports: int = 256
    max_row_map_work: int = 1_000_000
    max_exclusion_steps: int = 1_000_000
    max_exclusion_verify_steps: int = 1_000_000
    max_exclusion_indices: int = 100_000
    max_exclusion_bits: int = 8_000_000
    max_interval_transport_work: int = 1_000_000
    max_artifact_bytes: int = 8_000_000
    max_validation_work: int = 1_000_000
    max_axis: int = 1024
    max_matrix_bits: int = 8_000_000
    max_basis_bits: int = 8_000_000
    max_rank_steps: int = 1_000_000
    max_blocks: int = 100_000
    max_symbolic_terms: int = 100_000
    max_lift_comparison_units: int = 1_000_000
    max_lift_degree: int = 512
    max_polynomial_degree: int = 2048
    max_polynomial_operations: int = 10_000
    max_component_axis: int = 1024
    max_field_degree: int = 64
    max_characters: int = 10_000

    def __post_init__(self):
        for field in fields(self):
            value = getattr(self, field.name)
            if type(value) is not int or value < 0:
                raise ValueError(f"{field.name} must be a nonnegative integer")
        if max(self.max_lift_degree, self.max_polynomial_degree, self.max_field_degree) > 4095:
            raise ValueError("polynomial degrees exceed the workflow record word limit")


@dataclass(frozen=True)
class CyclicExecutionLimits(_CyclicWork, ExecutionLimits):
    """Override the additional cumulative allowances for cyclic proof imports."""


@dataclass(frozen=True)
class MemoryExecutionLimits(_MemoryWork, CyclicExecutionLimits):
    """Execution policy for programs containing matched memory experiments."""


class BudgetExceeded(Exception):
    def __init__(self, resource, requested, remaining):
        self.detail = dict(resource=resource, requested=requested, available=remaining)
        super().__init__(f"{resource} requires {requested}, available {remaining}")


class Ledger:
    """Candidates/checks/retained bytes/sparse validation units accumulate.

    Matrix/basis payload estimates and individual dimensions are per-operation
    ceilings. Report their largest attempted value, including refused attempts.
    """
    def __init__(self, limits, *, required_expansions=()):
        self.limits = limits
        self.components = {}
        self.expansions = dict.fromkeys(required_expansions)
        self.used = {k: 0 for k in ("candidates", "optional_checks", "transports", "witness_imports", "row_map_work",
                                    "artifact_bytes", "validation_work", "rank_steps", "lift_comparison_units",
                                    "exclusion_steps", "exclusion_verify_steps", "interval_transport_work")}
        if isinstance(limits, CyclicExecutionLimits):
            self.used.update(dict.fromkeys(CYCLIC_COUNTERS, 0))
        self.peak_requested = {k: 0 for k in ("axis", "matrix_bits", "basis_bits", "blocks", "symbolic_terms")}
        if isinstance(limits, MemoryExecutionLimits):
            self.used.update(dict.fromkeys(MEMORY_COUNTERS, 0))
            self.peak_requested.update({k: 0 for k in MEMORY_OPTIONS if k not in MEMORY_COUNTERS})

    def remaining(self, resource):
        return getattr(self.limits, "max_" + resource) - self.used[resource]

    def charge(self, resource, count):
        if type(count) is not int or count < 0:
            raise ValueError("invalid resource charge")
        available = self.remaining(resource)
        if count > available:
            raise BudgetExceeded(resource, count, available)
        self.used[resource] += count

    def bound(self, resource, size):
        if type(size) is not int or size < 0:
            raise ValueError("invalid resource request")
        self.peak_requested[resource] = max(size, self.peak_requested[resource])
        limit = getattr(self.limits, "max_" + resource)
        if size > limit:
            raise BudgetExceeded(resource, size, limit)

    def matrices(self, n, mx, mz):
        self.bound("axis", max(n, mx, mz))
        self.bound("matrix_bits", (mx + mz)*n + mx*mz)

    def basis(self, code):
        self.bound("basis_bits", 8*code.n**2 + 2*(code.hx.nrows + code.hz.nrows)*(code.n+1))

    def record(self):
        return {"limits": asdict(self.limits), "used": self.used.copy(),
                "peak_requested": self.peak_requested.copy()}
