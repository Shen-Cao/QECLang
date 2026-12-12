"""Compare the two node policies to complete pinned binary syndrome fibers."""
from itertools import product

import pytest

from qeclang.algebra import BinaryMatrix, SparseBinaryMatrix
from qeclang.decoding.branch import BranchDecoder, BranchResult


def _oracle(rows, n):
    """Build syndromes directly as parity sums, retaining all physical words."""
    checks = [tuple(i for i in range(n) if row >> i & 1) for row in rows]
    for bits in product((0, 1), repeat=n):
        word = sum(bit << i for i, bit in enumerate(bits))
        syndrome = sum((sum(bits[j] for j in sites) % 2) << i for i, sites in enumerate(checks))
        yield word, sum(bits), syndrome


def _pins(n):
    for fixed in product((None, 0, 1), repeat=n):
        yield (sum(1 << i for i, bit in enumerate(fixed) if bit is not None),
               sum(1 << i for i, bit in enumerate(fixed) if bit == 1))


def _compare(rows, n, pins, labels):
    packed = BinaryMatrix(rows, n)
    sparse = SparseBinaryMatrix.from_packed(packed)
    decoders = []
    for radius in range(n + 1):
        old, new = (packed, sparse) if (radius + sum(rows)) % 2 else (sparse, packed)
        decoders.append((BranchDecoder(old, max_weight=radius, bound="packing"),
                         BranchDecoder(new, max_weight=radius, bound="coverage")))
    candidates = list(_oracle(rows, n))
    queries = 0
    for mask, value in pins:
        minima = {}
        for word, weight, label in candidates:
            if word & mask != value:
                continue
            if label not in minima or minima[label][0] > weight:
                minima[label] = weight, {word}
            elif minima[label][0] == weight:
                minima[label][1].add(word)
        for syndrome in labels:
            minimum, tied = minima.get(syndrome, (n + 1, ()))
            for radius, (old, new) in enumerate(decoders):
                legacy = old.decode(syndrome, fixed_mask=mask, fixed_value=value)
                actual = new.decode(syndrome, fixed_mask=mask, fixed_value=value)
                if (not 1 <= actual.nodes <= legacy.nodes or legacy.error != actual.error
                        or legacy.weight != actual.weight or legacy.status != actual.status):
                    pytest.fail(f"changed decision for {rows}, {n=}, {mask=}, {value=}, "
                                f"{syndrome=}, {radius=}: {legacy}, {actual}")
                if minimum <= radius:
                    assert actual.status == "found" and actual.weight == minimum and actual.error in tied
                else:
                    assert actual.status == "weight_limit" and actual.error is actual.weight is None
                queries += 1
    return queries


def test_all_small_matrices_syndromes_and_pin_assignments():
    matrices = queries = 0
    for m, n in product(range(5), repeat=2):
        if m * n > 9:
            continue
        assignments = tuple(_pins(n))
        for rows in product(range(1 << n), repeat=m):
            matrices += 1
            queries += _compare(rows, n, assignments, range(1 << m))
    assert (matrices, queries) == (1235, 1_028_401)


@pytest.mark.parametrize("rows", [
    (0b1111111, 0b1011010, 0b0110011, 0b1010111, 0b1001011, 0b1101001, 0b1101001),
    (0, 1, 3, 12, 48, 63, 1, 12),
    (0b11001110, 0b10101111, 0b01110001, 0b10011001, 0b01000110, 0b11011111),
])
def test_redundancy_disconnected_sites_and_mixed_column_degrees(rows):
    pins = [(0, 0), (0b10101010, 0b10001000), (0b00111001, 0), (0b11001111, 0b10000101)]
    _compare(rows, 8, pins, range(1 << len(rows)))


def test_large_check_degree_and_high_syndrome_bits():
    rows = (31,) + (1,) * 63 + (2, 4, 8, 16)
    feasible = {label for _, _, label in _oracle(rows, 5)}
    labels = feasible | {label ^ (1 << 63) for label in feasible}
    _compare(rows, 5, [(0, 0), (17, 1), (3, 0), (23, 23)], labels)


def test_coverage_removes_a_pass_child_that_greedy_packing_cannot_exclude():
    # Row zero intersects every other row. The first four demands share
    # a degree-four site and each remaining demand has degree two. The
    # sum of reciprocal coverages is 4/4 + 4/2 = 3, above the radius.
    matrix = BinaryMatrix((31, 1, 1, 1, 2, 4, 8, 16), 5)
    default = BranchDecoder(matrix, max_weight=2)
    explicit = BranchDecoder(matrix, max_weight=2, bound="packing")
    assert default.configuration == explicit.configuration == dict(
        max_weight=2, max_nodes=100_000, max_variables=4096, max_checks=4096, max_edges=100_000,
        max_bits=8_000_000, payload_bits=179, order="least_choices_then_residual_weight_and_site")
    assert default.decode(255) == explicit.decode(255) == BranchResult(None, None, 2, "weight_limit")
    strong = BranchDecoder(matrix, max_weight=2, max_nodes=1, bound="coverage")
    assert strong.decode(255) == BranchResult(None, None, 1, "weight_limit")
    assert BranchDecoder(matrix, max_weight=2, max_nodes=1).decode(255).status == "budget_exhausted"
    assert BranchDecoder(matrix, max_weight=5).decode(255) == BranchResult(31, 5, 12, "found")


def test_child_pruning_saves_a_visit_and_preserves_the_first_feasible_tie():
    # Both first-row sites leave four violations. Pricing all current demands
    # gives 5/3, so the root survives at depth two. Site 0 covers only 1/3,
    # leaving a cost of 4/3 for one bit. Site 1 permits either site 3 or 5.
    matrix = BinaryMatrix((3, 6, 44, 44, 18, 42, 42), 6)
    tied = {word for word, weight, label in _oracle(matrix.rows, 6) if weight <= 2 and label == 31}
    assert tied == {10, 34}
    for mask, choice in ((0, 10), (8, 34)):
        assert BranchDecoder(matrix, max_weight=2).decode(31, fixed_mask=mask) == (
            BranchResult(choice, 2, 5, "found"))
        tight = dict(max_weight=2, max_nodes=4)
        assert BranchDecoder(matrix, **tight).decode(31, fixed_mask=mask).status == "budget_exhausted"
        result = BranchDecoder(matrix, bound="coverage", **tight).decode(31, fixed_mask=mask)
        assert result == BranchResult(choice, 2, 4, "found")


@pytest.mark.parametrize("rows,n,syndrome,radius,mask,value,legacy", [
    ((3, 20, 24), 5, 7, 5, 0, 0, BranchResult(17, 2, 3, "found")),
    ((22, 21, 3), 5, 7, 4, 2, 0, BranchResult(None, None, 11, "weight_limit")),
    ((19, 21, 25), 5, 7, 4, 1, 1, BranchResult(1, 1, 1, "found")),
    ((1, 3, 7, 15), 4, 9, 4, 0, 0, BranchResult(11, 3, 7, "found")),
    ((31, 1, 1, 1, 2, 4, 8, 16), 5, 255, 5, 0, 0, BranchResult(31, 5, 12, "found")),
])
def test_first_tied_choice_and_every_cutoff_in_interleaved_calls(rows, n, syndrome, radius, mask, value, legacy):
    packed = BinaryMatrix(rows, n)
    pins = dict(fixed_mask=mask, fixed_value=value)
    for matrix in (packed, SparseBinaryMatrix.from_packed(packed)):
        assert BranchDecoder(matrix, max_weight=radius).decode(syndrome, **pins) == legacy
        for bound in ("packing", "coverage"):
            full = BranchDecoder(matrix, max_weight=radius, bound=bound).decode(syndrome, **pins)
            assert full == BranchResult(legacy.error, legacy.weight, full.nodes, legacy.status)
            assert full.nodes <= legacy.nodes
            if bound == "packing":
                assert full == legacy
            for cap in range(legacy.nodes + 1):
                decoder = BranchDecoder(matrix, max_weight=radius, max_nodes=cap, bound=bound)
                expected = full if cap >= full.nodes else BranchResult(None, None, cap, "budget_exhausted")
                assert decoder.decode(syndrome, **pins) == expected
                decoder.decode(0, fixed_mask=(1 << n) - 1, fixed_value=0)
                assert decoder.decode(syndrome, **pins) == expected
