"""Direct syndrome-fiber checks for integer root and child exclusions."""
from itertools import product
import json

import pytest

from qeclang.algebra import BinaryMatrix, SparseBinaryMatrix
from qeclang.analysis.certificate_io import presentation_fingerprint
from qeclang.decoding.coverage_bound import coverage_pruning
from qeclang.decoding.coverage_certificate import certify_coverage_cut, check_coverage_cut


def _compare(rows, n):
    checks = BinaryMatrix(rows, n)
    columns = [sum(((row >> j) & 1) << i for i, row in enumerate(rows)) for j in range(n)]
    degree = max(map(int.bit_count, columns), default=0)
    fibers = [[] for _ in range(1 << len(rows))]
    for word in range(1 << n):
        syndrome = sum(((row & word).bit_count() % 2) << i for i, row in enumerate(rows))
        fibers[syndrome].append(word)
    root = children = 0
    for syndrome, words in enumerate(fibers):
        violated = [i for i in range(len(rows)) if syndrome >> i & 1]
        for forbidden in range(1 << n):
            eligible = [j for j in range(n) if not forbidden >> j & 1]
            applicable = violated and all(rows[i] & ~forbidden for i in violated)
            for radius in range(n+1):
                blocked = (coverage_pruning(rows, columns, violated, forbidden, degree, radius, eligible)
                           if applicable else 0)
                for child in [None, *(eligible if radius else ())]:
                    params = dict(remaining=radius, child=child, forbidden=forbidden)
                    proof = certify_coverage_cut(checks, syndrome, **params)
                    expected = blocked is None or child is not None and bool(blocked >> child & 1)
                    assert (proof is not None) == expected
                    if proof is None:
                        continue
                    assert check_coverage_cut(checks, syndrome, proof, **params)
                    assert not any(not (word & forbidden) and word.bit_count() <= radius and
                                   (child is None or word >> child & 1) for word in words)
                    root += int(child is None)
                    children += int(child is not None)
    return root, children


def test_small_matrices_syndromes_and_forbidden_sets():
    roots = children = 0
    for m, n in product(range(4), repeat=2):
        for rows in product(range(1 << n), repeat=m):
            a, b = _compare(rows, n)
            roots += a
            children += b
    assert (roots, children) == (16_135, 12_135)


def test_child_certificate_excludes_only_completions_using_that_site():
    checks = BinaryMatrix((3, 1, 4), 3)
    # Sites 0 and 2 solve the syndrome at radius two. Site 1 cannot participate.
    assert checks.matvec(5) == 7 and certify_coverage_cut(checks, 7, remaining=2) is None
    assert certify_coverage_cut(checks, 7, remaining=2, child=0) is None
    proof = certify_coverage_cut(checks, 7, remaining=2, child=1)
    assert proof["prices"] == [12, 12, 24] and proof["capacity"] == 24
    assert proof["source"] == presentation_fingerprint(checks)
    assert check_coverage_cut(checks, 7, json.loads(json.dumps(proof)), child=1, remaining=2)
    # A different feasible set of prices has the same strict cutoff.
    other = {**proof, "capacity": 1, "prices": [0, 1, 1]}
    assert check_coverage_cut(checks, 7, other, child=1, remaining=2)
    with pytest.raises(ValueError, match="capacity"):
        check_coverage_cut(checks, 7, {**other, "prices": [1, 1, 1]}, child=1, remaining=2)
    with pytest.raises(ValueError, match="strict"):
        check_coverage_cut(checks, 7, {**other, "prices": [0, 1, 0]}, child=1, remaining=2)


def test_repeated_checks_and_tiers_use_the_actual_global_degree():
    rows = tuple(1 << i for i in range(6) for _ in range(i+1)) + (0,)
    checks, syndrome = BinaryMatrix(rows, 6), (1 << 21)-1
    proof = certify_coverage_cut(checks, syndrome, remaining=5)
    assert proof["capacity"] == 72
    assert proof["prices"] == [72] + [36]*2 + [24]*3 + [18]*4 + [12]*11 + [0]
    assert check_coverage_cut(checks, syndrome, proof, remaining=5)
    proof["prices"][-1] = 1
    with pytest.raises(ValueError, match="satisfied"):
        check_coverage_cut(checks, syndrome, proof, remaining=5)
    # A forbidden column can exceed capacity but never participates.
    blocked = BinaryMatrix((3, 5, 9), 4)
    cut = certify_coverage_cut(blocked, 7, forbidden=1, remaining=2)
    assert cut["prices"] == [36, 36, 36]
    assert check_coverage_cut(blocked, 7, cut, forbidden=1, remaining=2)


def test_unbounded_values_booleans_and_foreign_nodes_are_refused():
    checks = BinaryMatrix((3, 1, 4), 3)
    proof = certify_coverage_cut(checks, 7, remaining=2, child=1)
    for changes in ({"extra": 1}, {"remaining": 2.0}, {"child": True}, {"capacity": True},
                    {"prices": [False, 1, 1]}, {"prices": [0, -1, 1]}, {"prices": [0, 1 << 63, 0]},
                    {"prices": [0]}, {"prices": tuple(proof["prices"])}, {"capacity": 1 << 63},
                    {"syndrome": "0x07"}, {"forbidden": 0}, {"schema": "foreign"}):
        with pytest.raises(ValueError):
            check_coverage_cut(checks, 7, {**proof, **changes}, remaining=2, child=1)
    for matrix, label, forbidden, remaining, child in (
            (BinaryMatrix((1, 3, 4), 3), 7, 0, 2, 1), (checks, 3, 0, 2, 1),
            (checks, 7, 1, 2, 1), (checks, 7, 0, 1, 1), (checks, 7, 0, 2, None)):
        with pytest.raises(ValueError, match="different"):
            check_coverage_cut(matrix, label, proof, forbidden=forbidden, remaining=remaining, child=child)


def test_limits_precede_large_axis_allocation_and_apply_to_both_sides():
    matrix = BinaryMatrix.identity(2)
    proof = certify_coverage_cut(matrix, 3, remaining=1)
    for run in (certify_coverage_cut, lambda c, s, **kw: check_coverage_cut(c, s, proof, **kw)):
        for options in ({"max_axis": 1}, {"max_bits": 0}, {"max_axis": False}, {"max_bits": 1 << 100},
                        {"remaining": True}, {"remaining": -1}, {"child": False}, {"child": 2},
                        {"child": 1, "forbidden": 2}, {"child": 1, "remaining": 0}, {"forbidden": True},
                        {"forbidden": 4}):
            with pytest.raises(ValueError):
                run(matrix, 3, **{"remaining": 1, **options})
        for bad in (True, 3.0, -1, 4):
            with pytest.raises(ValueError):
                run(matrix, bad, remaining=1)
        with pytest.raises(ValueError):
            run(SparseBinaryMatrix.from_packed(matrix), 3, remaining=1)
        with pytest.raises(ValueError, match="max_axis"):
            run(BinaryMatrix((), 2**100), 0, remaining=0)
