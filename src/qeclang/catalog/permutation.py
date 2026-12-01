"""Bounded deterministic CSS permutation search with checked generator maps.

X/Z sectors remain fixed. Pruning uses row-space invariants and exact projected
subspaces, never weights/degrees of a particular generator presentation. A
budget refusal is unresolved, not evidence of inequivalence or novelty.
"""
from collections import Counter
from dataclasses import asdict, dataclass

from qeclang.algebra import BinaryMatrix
from qeclang.algebra.binary import set_bits
from qeclang.algebra.tracked import tracked_basis, tracked_reduce
from qeclang.analysis.certificate_io import presentation_fingerprint
from qeclang.codes import CSSCode
from qeclang.workflow.relations import check_relation
from qeclang.workflow.row_equivalence import verify_row_equivalence


@dataclass(frozen=True)
class PermutationLimits:
    max_nodes: int = 10_000
    max_steps: int = 1_000_000
    max_axis: int = 64
    max_matrix_bits: int = 1_000_000
    max_map_bits: int = 1_000_000
    max_map_indices: int = 100_000

    def __post_init__(self):
        if any(type(value) is not int or value < 0 for value in vars(self).values()):
            raise ValueError("permutation limits must be nonnegative integers")


class _Limit(Exception):
    pass


class _Work:
    def __init__(self, limits):
        self.limits = limits
        self.steps = self.nodes = self.leaf_tests = self.map_indices = 0

    def charge(self, amount=1):
        if self.steps + amount > self.limits.max_steps:
            raise _Limit("arithmetic/proof proxy exceeds max_steps")
        self.steps += amount

    def node(self):
        if self.nodes == self.limits.max_nodes:
            raise _Limit("permutation search exceeds max_nodes")
        self.nodes += 1


def _rref(rows, width, work):
    rows, lead = list(rows), 0
    for column in range(width):
        if lead == len(rows):
            break
        work.charge()
        pivot = None
        for index in range(lead, len(rows)):
            work.charge()
            if (rows[index] >> column) & 1:
                pivot = index
                break
        if pivot is None:
            continue
        rows[lead], rows[pivot] = rows[pivot], rows[lead]
        for index in range(len(rows)):
            work.charge()
            if index != lead and (rows[index] >> column) & 1:
                rows[index] ^= rows[lead]
        lead += 1
    return tuple(rows[:lead])


def _project(rows, sites, work):
    projected = []
    for row in rows:
        work.charge(1 + len(sites))
        projected.append(sum(((row >> site) & 1) << j for j, site in enumerate(sites)))
    return _rref(projected, len(sites), work)


def _colors(bases, width, work):
    sectors = []
    for rows in bases:
        work.charge(width)
        columns = [0] * width
        for i, row in enumerate(rows):
            work.charge()
            for site in set_bits(row):
                work.charge()
                columns[site] |= 1 << i
        work.charge(2 * width)
        counts = Counter(columns)
        sectors.append(tuple((word == 0, counts[word]) for word in columns))
    return tuple(tuple(value for sector in sectors for value in sector[site]) for site in range(width))


def _map_word(row, permutation, work):
    work.charge(1 + row.bit_count())
    return sum(1 << permutation[site] for site in set_bits(row))


def _coefficients(old, new, work):
    basis = tracked_basis(old, work)
    result = []
    for original in new:
        work.charge()
        coefficients, _ = tracked_reduce(original, basis, work)
        if coefficients is None:
            raise ArithmeticError("candidate row-space equality did not yield generator maps")
        count = coefficients.bit_count()
        if count > work.limits.max_map_indices - work.map_indices:
            raise _Limit("generator-map coefficients exceed max_map_indices")
        work.charge(1 + count)
        work.map_indices += count
        result.append(list(set_bits(coefficients)))
    return result


def _verified_maps(source, target, permutation, work):
    n = source.n
    sizes = ((source.hx.nrows, target.hx.nrows), (source.hz.nrows, target.hz.nrows))
    payload = sum(3 * n * (s + t + 2) + 2 * s * t for s, t in sizes)
    if payload > work.limits.max_map_bits:
        raise _Limit("generator-map workspace exceeds max_map_bits")
    hx = tuple(_map_word(row, permutation, work) for row in source.hx.rows)
    hz = tuple(_map_word(row, permutation, work) for row in source.hz.rows)
    # Reserve a conservative constructor-validation proxy before admission.
    work.charge((len(hx) + len(hz)) * (n + 1) + len(hx) * len(hz))
    moved = CSSCode(BinaryMatrix(hx, n), BinaryMatrix(hz, n))
    maps = {}
    for key, old, new in (("x_forward", hx, target.hx.rows), ("x_reverse", target.hx.rows, hx),
                          ("z_forward", hz, target.hz.rows), ("z_reverse", target.hz.rows, hz)):
        maps[key] = _coefficients(old, new, work)
    rows = sum(s + t for s, t in sizes)
    permutation_check = 8 + 4 * n + 4 * (2 * len(hx) + 2 * len(hz)) + 3 * (source.hx.nnz + source.hz.nnz)
    work.charge(permutation_check + 8 + 5 * rows + 2 * work.map_indices)
    check_relation("css.permute", source, moved, {"permutation": permutation})
    verify_row_equivalence(moved, target, maps)
    return maps


def _search(source_bases, target_bases, source_colors, target_colors, n, work):
    work.charge(n * n)
    domains = {color: tuple(j for j, value in enumerate(target_colors) if value == color)
               for color in set(source_colors)}
    work.charge(n * max(1, n.bit_length()))
    order = sorted(range(n), key=lambda i: (len(domains[source_colors[i]]), i))
    prefixes = [None] + [tuple(_project(rows, order[:depth], work) for rows in source_bases[:2])
                         for depth in range(1, n + 1)]
    permutation, positions, used = [-1] * n, [0] * n, set()
    depth = 0
    while depth >= 0:
        site = order[depth]
        candidates = domains[source_colors[site]]
        if positions[depth] == len(candidates):
            positions[depth] = 0
            depth -= 1
            if depth >= 0:
                old_site = order[depth]
                used.remove(permutation[old_site])
                permutation[old_site] = -1
            continue
        target = candidates[positions[depth]]
        positions[depth] += 1
        work.charge()
        if target in used:
            continue
        work.node()
        permutation[site] = target
        used.add(target)
        sites = [permutation[i] for i in order[:depth + 1]]
        projected = tuple(_project(rows, sites, work) for rows in target_bases[:2])
        if projected == prefixes[depth + 1]:
            if depth + 1 == n:
                work.leaf_tests += 1
                return permutation
            depth += 1
            positions[depth] = 0
        else:
            if depth + 1 == n:
                work.leaf_tests += 1
            used.remove(target)
            permutation[site] = -1
    return None


def find_css_permutation(source, target, *, limits=PermutationLimits()) -> dict:
    """Decide bounded fixed-sector qubit-permutation equivalence when possible.

    A verified result includes old-site→new-site coordinates and independently
    checked maps from the permuted original source generators to the target.
    nodes counts nonempty DFS assignment extensions, including pruned ones;
    identity-coordinate fast cases use zero nodes. No permutations are eagerly
    enumerated. Inequivalent is returned only for a sound invariant mismatch or
    completed traversal; exhaustion of any resource returns unresolved.

    Steps are arithmetic/verification proxies, not elapsed time. Matrix/map bits
    bound conservative packed workspace, excluding Python overhead and serialized
    index arrays (separately bounded by max_map_indices). Hashing is bookkeeping
    outside the arithmetic proxy. Oversized inputs are refused before hashing.
    """
    if not isinstance(source, CSSCode) or not isinstance(target, CSSCode):
        raise TypeError("permutation search requires two positive packed CSSCode objects")
    if not isinstance(limits, PermutationLimits):
        raise TypeError("limits must be PermutationLimits")
    work = _Work(limits)
    identifiers = [None, None]

    def result(status, reason, permutation=None, maps=None, exhaustive=False):
        return {"schema": "qeclang.css_permutation.v1", "scope": "positive_binary_css_fixed_sector_site_permutations",
                "source": identifiers[0], "target": identifiers[1], "status": status,
                "permutation": permutation, "maps": maps, "nodes": work.nodes, "steps": work.steps,
                "leaf_tests": work.leaf_tests, "map_indices": work.map_indices,
                "complete_in_scope": status != "unresolved", "exhaustive": exhaustive,
                "reason": reason, "limits": asdict(limits)}

    try:
        matrices = (source.hx, source.hz, target.hx, target.hz)
        if max(source.n, target.n, *(m.nrows for m in matrices)) > limits.max_axis:
            raise _Limit("input dimensions exceed max_axis")
        n = source.n
        input_bits = sum(m.ncols * m.nrows for m in matrices)
        workspace = 3 * input_bits + 8 * max(n, target.n) ** 2
        if workspace > limits.max_matrix_bits:
            raise _Limit("input and row-space workspace exceed max_matrix_bits")
        identifiers[:] = [presentation_fingerprint(source), presentation_fingerprint(target)]
        if n != target.n:
            return result("inequivalent", "physical_qubit_count_mismatch")
        identity = list(range(n))
        if source.hx == target.hx and source.hz == target.hz:
            work.leaf_tests += 1
            return result("verified", "identical_ordered_checks", identity,
                          _verified_maps(source, target, identity, work))
        sx, sz, tx, tz = (_rref(matrix.rows, n, work) for matrix in matrices)
        if (len(sx), len(sz)) != (len(tx), len(tz)):
            return result("inequivalent", "sector_rank_mismatch")
        if (sx, sz) == (tx, tz):
            work.leaf_tests += 1
            return result("verified", "same_coordinate_row_spaces", identity,
                          _verified_maps(source, target, identity, work))
        ss, ts = _rref(sx + sz, n, work), _rref(tx + tz, n, work)
        if len(ss) != len(ts):
            return result("inequivalent", "sector_sum_rank_mismatch")
        sb, tb = (sx, sz, ss), (tx, tz, ts)
        colors_s, colors_t = _colors(sb, n, work), _colors(tb, n, work)
        if Counter(colors_s) != Counter(colors_t):
            return result("inequivalent", "column_class_invariant_mismatch")
        if limits.max_nodes == 0:
            raise _Limit("permutation search exceeds max_nodes")
        if workspace + n * n * (n + 1) > limits.max_matrix_bits:
            raise _Limit("projected-rowspace workspace exceeds max_matrix_bits")
        permutation = _search(sb, tb, colors_s, colors_t, n, work)
        if permutation is None:
            return result("inequivalent", "search_exhausted", exhaustive=True)
        return result("verified", "searched_permutation", permutation,
                      _verified_maps(source, target, permutation, work))
    except _Limit as error:
        return result("unresolved", str(error))


__all__ = ["PermutationLimits", "find_css_permutation"]
