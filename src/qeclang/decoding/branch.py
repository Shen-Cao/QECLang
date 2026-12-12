"""Bounded minimum-weight binary decoding from unsatisfied parity checks."""
from dataclasses import dataclass
from typing import Literal

from qeclang.algebra import BinaryMatrix, SparseBinaryMatrix
from qeclang.algebra.binary import set_bits, validate_vector
from .coverage_bound import coverage_bits, coverage_pruning


class BranchDecodingLimitExceeded(ValueError):
    """A shape or payload allowance prevented construction of the decoder."""


@dataclass(frozen=True)
class BranchResult:
    error: int | None
    weight: int | None
    nodes: int
    status: Literal["found", "weight_limit", "budget_exhausted"]

    @property
    def success(self):
        return self.status == "found"


def _count(value, name):
    if type(value) is not int or value < 0:
        raise ValueError(f"{name} must be a nonnegative integer")
    return value


def _admit(amount, cap, name):
    if amount > cap:
        raise BranchDecodingLimitExceeded(f"branch decoding exceeds {name} (requires {amount})")


class BranchDecoder:
    """Iterative deepening over supports satisfying a packed binary syndrome.

    The first solution has minimum Hamming weight. A weight_limit result
    excludes all solutions through max_weight, including the case of an
    inconsistent syndrome. A budget_exhausted result makes no such claim.

    The default bound packs disjoint violated rows. With bound="coverage",
    an additional integer set-cover bound prunes nodes and sibling choices
    without changing the order among feasible completions.

    A node is a visited support, including the root of each depth pass.
    The cap spans all passes per decode. Per-node work includes scanning
    residual checks and ordering the eligible sites of one row. The packed
    payload proxy includes rows, columns and a full stack of search masks
    and candidate site indices. Coverage additionally reserves temporary
    check/site masks, row indices and per-depth child exclusions. The
    estimate excludes the input, scalar bookkeeping,
    transient arithmetic, sorting scratch space and Python object overhead.
    """

    name = "binary_syndrome_branch"

    def __init__(self, checks, *, max_weight, max_nodes=100_000, bound="packing", max_variables=4096,
                 max_checks=4096, max_edges=100_000, max_bits=8_000_000):
        if not isinstance(checks, (BinaryMatrix, SparseBinaryMatrix)):
            raise TypeError("checks must be a packed or sparse binary matrix")
        if type(bound) is not str or bound not in ("packing", "coverage"):
            raise ValueError("bound must be packing or coverage")
        self.bound = bound
        self.max_nodes = _count(max_nodes, "max_nodes")
        self.max_weight = _count(max_weight, "max_weight")
        self.max_variables = _count(max_variables, "max_variables")
        self.max_checks = _count(max_checks, "max_checks")
        self.max_edges = _count(max_edges, "max_edges")
        self.max_bits = _count(max_bits, "max_bits")
        m, n = checks.shape
        _admit(n, max_variables, "max_variables")
        _admit(m, max_checks, "max_checks")
        _admit(checks.nnz, max_edges, "max_edges")
        if self.max_weight > n:
            raise ValueError("max_weight must not exceed the number of variables")
        weight = int.bit_count if isinstance(checks, BinaryMatrix) else len
        width = max(map(weight, checks.rows), default=0)
        self.payload_bits = 2*m*n + (max_weight+1)*(2*n + m + width*n.bit_length())
        if bound == "coverage":
            self.payload_bits += coverage_bits(n, m, max_weight)
        _admit(self.payload_bits, max_bits, "max_bits")
        self.checks = checks if isinstance(checks, BinaryMatrix) else checks.to_packed(max_bits=max_bits)
        columns = [0] * n
        for index, row in enumerate(self.checks.rows):
            for site in set_bits(row):
                columns[site] |= 1 << index
        self.columns = tuple(columns)
        self.degree = max((c.bit_count() for c in columns), default=0)
        self.odd = all(c.bit_count() % 2 for c in columns)

    @property
    def configuration(self):
        return {**({"bound": self.bound} if self.bound != "packing" else {}),
                "max_weight": self.max_weight, "max_nodes": self.max_nodes,
                "max_variables": self.max_variables, "max_checks": self.max_checks,
                "max_edges": self.max_edges, "max_bits": self.max_bits,
                "payload_bits": self.payload_bits, "order": "least_choices_then_residual_weight_and_site"}

    def _choices(self, syndrome, forbidden, remaining):
        """Pack disjoint demands and pick a violated check with few eligible sites."""
        if not remaining or syndrome.bit_count() > remaining*self.degree:
            return [], 0
        smallest = self.checks.ncols + 1
        best = occupied = packed = 0
        coverage = self.bound == "coverage" and remaining > 1
        violated = list(set_bits(syndrome)) if coverage else set_bits(syndrome)
        for index in violated:
            eligible = self.checks.rows[index] & ~forbidden
            if not eligible:
                return [], 0
            size = eligible.bit_count()
            if size < smallest:
                best, smallest = eligible, size
            if not occupied & eligible:
                packed += 1
                if packed > remaining:
                    return [], 0
                occupied |= eligible
        limit = (remaining-1)*self.degree
        sites = [site for site in set_bits(best)
                 if (syndrome ^ self.columns[site]).bit_count() <= limit]
        blocked = 0
        if coverage and sites:
            blocked = coverage_pruning(self.checks.rows, self.columns, violated, forbidden,
                                       self.degree, remaining, sites)
            if blocked is None or blocked.bit_count() == len(sites):
                return [], 0
        # Pop the most promising child first, breaking ties by increasing site.
        sites.sort(key=lambda site: ((syndrome ^ self.columns[site]).bit_count(), site), reverse=True)
        return sites, blocked

    def _depths(self, syndrome, allowance):
        weight = syndrome.bit_count()
        if not weight or not self.degree:
            return (0,)
        lower = (weight+self.degree-1)//self.degree
        if self.odd:
            lower += (weight-lower) % 2
        # Even a contradiction at the root consumes one node.
        if lower > allowance:
            return (0,)
        return range(lower, allowance+1, 2 if self.odd else 1)

    def decode(self, syndrome, *, fixed_mask=0, fixed_value=0):
        """Minimize total weight subject to H e = syndrome and e & fixed_mask = fixed_value.

        Fixed one bits count against the weight limit. Search only the
        unpinned sites after subtracting the fixed syndrome contribution.
        """
        syndrome = validate_vector(syndrome, self.checks.nrows, "syndrome")
        fixed_mask = validate_vector(fixed_mask, self.checks.ncols, "fixed_mask")
        fixed_value = validate_vector(fixed_value, self.checks.ncols, "fixed_value")
        if fixed_value & ~fixed_mask:
            raise ValueError("fixed_value must be supported on fixed_mask")
        if not self.max_nodes:
            return BranchResult(None, None, 0, "budget_exhausted")
        pinned = fixed_value.bit_count()
        if pinned > self.max_weight:
            return BranchResult(None, None, 1, "weight_limit")
        required = syndrome ^ self.checks.matvec(fixed_value) if fixed_value else syndrome
        nodes = 0
        for depth in self._depths(required, self.max_weight-pinned):
            stack = []
            selected, forbidden, residual = fixed_value, fixed_mask, required
            while True:
                if nodes == self.max_nodes:
                    return BranchResult(None, None, nodes, "budget_exhausted")
                nodes += 1
                if not residual:
                    if self.checks.matvec(selected) != syndrome or selected & fixed_mask != fixed_value:
                        raise ArithmeticError("branch correction failed the original check equations")
                    return BranchResult(selected, selected.bit_count(), nodes, "found")
                choices, blocked = self._choices(residual, forbidden, depth + pinned - selected.bit_count())
                while True:
                    # Skip an impossible sibling at its original position.
                    # Later siblings inherit the same exclusions and tie order.
                    while choices and blocked and (blocked >> choices[-1]) & 1:
                        forbidden |= 1 << choices.pop()
                    if choices or not stack:
                        break
                    selected, forbidden, residual, choices, blocked = stack.pop()
                if not choices:
                    break
                site = choices.pop()
                bit = 1 << site
                # Each solution belongs to the first sibling whose site it uses.
                # Exclude that site in all later siblings and in this child.
                forbidden |= bit
                if choices:
                    stack.append((selected, forbidden, residual, choices, blocked))
                selected |= bit
                residual ^= self.columns[site]
        return BranchResult(None, None, nodes, "weight_limit")


__all__ = ["BranchDecoder", "BranchDecodingLimitExceeded", "BranchResult"]
