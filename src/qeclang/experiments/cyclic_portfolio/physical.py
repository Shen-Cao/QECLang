"""Budgeted physical Z-sector evidence production for a scalar cyclic component."""
from dataclasses import dataclass, fields
from random import Random

from qeclang.analysis.region import RegionSearchLimits, find_region_logical
from qeclang.analysis.syndrome_branch import certify_syndrome_branch
from qeclang.constructions import LiftedProduct
from qeclang.workflow.lift_relations import check_lift, comparison_units


def _count(value, name):
    if type(value) is not int or not 0 <= value < 2**63:
        raise ValueError(f"{name} must be a nonnegative bounded integer")


@dataclass(frozen=True, slots=True)
class PhysicalLimits:
    """Per-workspace bounds, regional search policy and maximum branch depth.

    max_region_candidates counts nonzero kernel vectors per region. The
    regional step ceiling covers all regions combined, including sampling.
    max_indices bounds each region and the index count of each branch proof.
    """
    max_axis: int = 1024
    max_matrix_bits: int = 8_000_000
    max_indices: int = 100_000
    max_through: int = 15
    regions: int = 16
    max_region_candidates: int = 511
    seed: int = 104729
    max_region_steps: int = 4_200_000

    def __post_init__(self):
        for field in fields(self):
            if field.name == "seed":
                if type(self.seed) is not int or self.seed.bit_length() > 4096:
                    raise ValueError("seed must be a portable integer")
            else:
                _count(getattr(self, field.name), field.name)


def _record(out, method, status, steps, reason=None, **details):
    out["steps"] += steps
    out["attempts"].append(dict(method=method, status=status, steps=steps, reason=reason, **details))


def _retain(out, certificate, upper):
    if certificate is None:
        return upper
    best = out["witness"]
    weight = certificate["claim"]["distance_upper_bound"]
    if best is None or weight < best["claim"]["distance_upper_bound"]:
        out["witness"] = certificate
    return min(upper, weight)


def _regions(code, size, lower, upper, limits, max_steps, out):
    rng = Random(limits.seed)
    ceiling = min(max_steps, out["steps"] + limits.max_region_steps)
    for index in range(limits.regions):
        if lower >= upper:
            break
        remaining = ceiling - out["steps"]
        if remaining <= size:
            _record(out, "region", "budget_exhausted", 0, "insufficient steps to sample a region",
                    index=index, seed=limits.seed, region_size=size, candidates=0, upper_bound=None)
            break
        sites = rng.sample(range(code.n), size)
        policy = RegionSearchLimits(max_axis=limits.max_axis, max_region=size,
                                    max_matrix_bits=limits.max_matrix_bits,
                                    max_candidates=limits.max_region_candidates, max_steps=remaining-size)
        search = find_region_logical(code, "z", sites, limits=policy)
        out["candidates"] += search["candidates_started"]
        _record(out, "region", search["status"], size + search["steps"], search["reason"],
                seed=limits.seed, index=index, region_size=size, candidates=search["candidates_started"],
                upper_bound=search["upper_bound"])
        upper = _retain(out, search["upper_witness"], upper)
        if search["stop"] and search["stop"]["resource"] != "max_candidates":
            break
    return upper


def _branches(code, lower, upper, limits, max_steps, out):
    translation = None
    while lower < upper and lower <= limits.max_through:
        # At depth ten and above, retain each layer before risking a deeper traversal.
        through = min(upper - 1, lower + int(lower < 10), limits.max_through)
        setup = code.n if translation is None else 0
        remaining = max_steps - out["steps"]
        if remaining <= setup or limits.max_indices < code.n:
            reason = "translation exceeds max_indices" if limits.max_indices < code.n else "insufficient branch steps"
            _record(out, "syndrome_branch", "budget_exhausted", 0, reason,
                    through=through, nodes=0, upper_bound=None)
            break
        if translation is None:
            order = code.n//2
            translation = [base + (i+1) % order for base in (0, order) for i in range(order)]
        result = certify_syndrome_branch(
            code, "z", through, permutations=[translation], max_steps=remaining-setup,
            max_axis=limits.max_axis, max_bits=limits.max_matrix_bits, max_indices=limits.max_indices,
        )
        witness = result["witness"]
        weight = witness["claim"]["distance_upper_bound"] if witness else None
        _record(out, "syndrome_branch", result["status"], setup + result["steps"], result["reason"],
                through=through, nodes=result["nodes"], upper_bound=weight)
        if result["status"] == "excluded":
            out["exclusion"] = result
            lower = through + 1
        elif witness:
            upper = _retain(out, witness, upper)
        else:
            break


def _lower(lift, size, regions, branch, limits, max_steps, out):
    n, (mx, mz) = lift.n, lift.check_counts
    if n > limits.max_axis:
        reason = "physical width exceeds max_axis"
    elif n*(mx+mz) + mx*mz > limits.max_matrix_bits:
        reason = "physical payload exceeds max_matrix_bits"
    elif limits.max_indices < (size if regions else n):
        reason = "physical index count exceeds max_indices"
    else:
        cost = comparison_units(lift) + mx*mz
        remaining = max_steps - cost
        can_sample = regions and min(remaining, limits.max_region_steps) > size
        can_branch = branch and remaining > n and limits.max_indices >= n
        if can_sample or can_branch:
            code = lift.lower(max_sites=limits.max_axis, max_bits=limits.max_matrix_bits, max_blocks=4)
            check_lift(lift, code)
            _record(out, "lower", "completed", cost)
            out["expanded"] = True
            return code
        reason = "insufficient allowance for expansion and search"
    _record(out, "lower", "budget_exhausted", 0, reason)
    return None


def physical_search(lift, rank_x, lower, upper, *, limits=PhysicalLimits(), max_steps):
    """Return the best physical witness and deepest complete exclusion found.

    The input rank and endpoints are scheduling hints. Consumers must check
    the physical lift and retained evidence before deriving an interval.
    Costs charge lift comparison units plus one per X/Z check pair, one per
    sampled site and initial translation index, and all admitted search steps.
    candidates counts regional kernel vectors. Branch attempts report their
    own node counts. Hashing, Python overhead and bit complexity are excluded.
    """
    if not isinstance(lift, LiftedProduct) or not isinstance(limits, PhysicalLimits):
        raise TypeError("expected a LiftedProduct and PhysicalLimits")
    if lift.a.shape != (1, 1) or lift.b.shape != (1, 1) or len(lift.a.orders) != 1:
        raise ValueError("physical portfolio requires scalar cyclic seeds")
    _count(max_steps, "max_steps")
    n = lift.n
    if type(rank_x) is not int or not 0 <= rank_x <= n//2:
        raise ValueError("invalid scalar cyclic rank")
    out = dict(steps=0, candidates=0, expanded=False, attempts=[], witness=None, exclusion=None)
    if rank_x == n//2 and lower is upper is None:
        return out
    if type(lower) is not int or type(upper) is not int or not 1 <= lower <= upper <= n:
        raise ValueError("invalid physical distance interval")
    regions = bool(limits.regions and limits.max_region_candidates and limits.max_region_steps)
    branch = lower <= limits.max_through
    if lower == upper or not (regions or branch):
        return out
    size = min(rank_x + 9, n)
    code = _lower(lift, size, regions, branch, limits, max_steps, out)
    if code is None:
        return out
    if regions:
        upper = _regions(code, size, lower, upper, limits, max_steps, out)
    if branch:
        _branches(code, lower, upper, limits, max_steps, out)
    return out
