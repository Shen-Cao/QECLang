from dataclasses import replace

import pytest

from qeclang.algebra import BinaryMatrix as B
from qeclang.catalog.permutation import PermutationLimits, find_css_permutation
from qeclang.codes import CSSCode, Pauli, StabilizerCode
from qeclang.constructions import shor, steane, toric
from qeclang.transforms import permute_qubits
from qeclang.workflow.relations import check_relation
from qeclang.workflow.row_equivalence import verify_row_equivalence


def transformed(code, permutation):
    moved = permute_qubits(code, permutation)
    def rows(matrix):
        source = list(reversed(matrix.rows))
        if len(source) >= 2:
            source[0] ^= source[1]
        return B(tuple(source) + (0,) + tuple(source[:1]), matrix.ncols)
    return CSSCode(rows(moved.hx), rows(moved.hz))


def assert_verified(source, target, result):
    assert result["status"] == "verified", result
    assert result["complete_in_scope"] and not result["exhaustive"]
    permutation = result["permutation"]
    assert sorted(permutation) == list(range(source.n))
    moved = permute_qubits(source, permutation)
    check_relation("css.permute", source, moved, {"permutation": permutation})
    verify_row_equivalence(moved, target, result["maps"])


@pytest.mark.parametrize("code,permutation", [
    (steane(), [1, 4, 0, 6, 3, 2, 5]),
    (shor(), [8, 2, 4, 6, 0, 7, 3, 1, 5]),
    (toric(2), [2, 5, 0, 7, 3, 1, 6, 4]),
])
def test_unknown_permutation_and_generator_changes(code, permutation):
    target = transformed(code, permutation)
    result = find_css_permutation(code, target)
    assert_verified(code, target, result)
    assert result == find_css_permutation(code, target)
    assert result["map_indices"] == sum(len(row) for rows in result["maps"].values() for row in rows)
    assert result["nodes"] <= result["limits"]["max_nodes"]
    assert result["steps"] <= result["limits"]["max_steps"]


def test_identity_and_rowspace_fast_paths_work_without_search_nodes():
    source = steane()
    limits = PermutationLimits(max_nodes=0)
    identical = find_css_permutation(source, source, limits=limits)
    assert_verified(source, source, identical)
    assert identical["reason"] == "identical_ordered_checks" and identical["nodes"] == 0
    target = transformed(source, list(range(source.n)))
    equivalent = find_css_permutation(source, target, limits=limits)
    assert_verified(source, target, equivalent)
    assert equivalent["reason"] == "same_coordinate_row_spaces" and equivalent["nodes"] == 0


def test_empty_and_redundant_zero_generators():
    for source, target in (
        (CSSCode(B((), 0), B((), 0)), CSSCode(B((0, 0), 0), B((0,), 0))),
        (CSSCode(B((), 4), B((), 4)), CSSCode(B((0,), 4), B((0, 0), 4))),
        (CSSCode(B((3, 3, 0), 2), B((3,), 2)), CSSCode(B((3,), 2), B((0, 3, 3), 2))),
    ):
        result = find_css_permutation(source, target, limits=PermutationLimits(max_nodes=0))
        assert_verified(source, target, result)


def test_fixed_sectors_and_joint_rowspace_invariants_are_sound():
    source = CSSCode(B((), 3), B((3, 6), 3))
    swapped = CSSCode(source.hz, source.hx)
    result = find_css_permutation(source, swapped)
    assert result["status"] == "inequivalent" and result["reason"] == "sector_rank_mismatch"
    assert result["complete_in_scope"] and not result["exhaustive"]
    source = toric(2)
    target = CSSCode(source.hx, source.hx)
    assert source.n == target.n and source.k == target.k
    result = find_css_permutation(source, target)
    assert result["status"] == "inequivalent" and result["reason"] == "sector_sum_rank_mismatch"
    assert result["nodes"] == 0


def test_complete_negative_search_and_cutoff_are_distinguished():
    # Four distinct nonzero columns of rank3: one set contains a dependent
    # triple, while the other has only the weight-four dependence.
    source = CSSCode(B((9, 10, 4), 4), B((), 4))
    target = CSSCode(B((9, 10, 12), 4), B((), 4))
    result = find_css_permutation(source, target)
    assert result["status"] == "inequivalent" and result["reason"] == "search_exhausted"
    assert result["exhaustive"] and result["complete_in_scope"] and result["nodes"] > 0
    stopped = find_css_permutation(source, target,
        limits=PermutationLimits(max_nodes=result["nodes"] - 1))
    assert stopped["status"] == "unresolved" and not stopped["exhaustive"]
    assert not stopped["complete_in_scope"] and stopped["maps"] is stopped["permutation"] is None


def test_zero_node_limit_precedes_projection_materialization(monkeypatch):
    import qeclang.catalog.permutation as module

    source = CSSCode(B((), 4), B((3, 6), 4))
    target = transformed(source, [1, 3, 2, 0])
    def forbidden(*args, **kwargs):
        raise AssertionError("zero-node refusal must precede projection construction")
    monkeypatch.setattr(module, "_project", forbidden)
    result = find_css_permutation(source, target, limits=PermutationLimits(max_nodes=0))
    assert result["status"] == "unresolved" and result["nodes"] == 0


def test_shape_refusal_precedes_fingerprinting(monkeypatch):
    import qeclang.catalog.permutation as module

    source = CSSCode(B((), 10**12), B((), 10**12))
    def forbidden(*args, **kwargs):
        raise AssertionError("unadmitted input must not be serialized")
    monkeypatch.setattr(module, "presentation_fingerprint", forbidden)
    result = find_css_permutation(source, source)
    assert result["status"] == "unresolved" and result["steps"] == result["nodes"] == 0
    assert result["source"] is result["target"] is None


@pytest.mark.parametrize("limits", [PermutationLimits(max_steps=0),
    PermutationLimits(max_matrix_bits=0), PermutationLimits(max_map_bits=0),
    PermutationLimits(max_map_indices=0)])
def test_all_resource_failures_withhold_verified_payloads(limits):
    result = find_css_permutation(steane(), steane(), limits=limits)
    assert result["status"] == "unresolved" and not result["complete_in_scope"]
    assert result["maps"] is result["permutation"] is None
    assert result["steps"] <= limits.max_steps and result["map_indices"] <= limits.max_map_indices


def test_arithmetic_budget_boundary_and_no_unmetered_producer_calls(monkeypatch):
    source = steane()
    target = transformed(source, [1, 4, 0, 6, 3, 2, 5])
    complete = find_css_permutation(source, target)
    assert_verified(source, target, complete)
    assert find_css_permutation(source, target,
        limits=PermutationLimits(max_steps=complete["steps"]))["status"] == "verified"
    limited = find_css_permutation(source, target,
        limits=PermutationLimits(max_steps=complete["steps"] - 1))
    assert limited["status"] == "unresolved"
    def forbidden(*args, **kwargs):
        raise AssertionError("pair search must use charged algebra, not hidden rank/solve")
    for method in ("rank", "solve", "rref", "nullspace"):
        monkeypatch.setattr(B, method, forbidden)
    assert find_css_permutation(source, target)["status"] == "verified"


def test_declared_scope_width_and_limit_validation():
    empty = CSSCode(B((), 0), B((), 0))
    free = CSSCode(B((), 1), B((), 1))
    result = find_css_permutation(empty, free)
    assert result["status"] == "inequivalent" and result["complete_in_scope"]
    assert result["reason"] == "physical_qubit_count_mismatch"
    with pytest.raises(TypeError):
        find_css_permutation(free, StabilizerCode(1, (Pauli.from_label("-Z"),)))
    for invalid in (-1, True, 1.5):
        with pytest.raises(ValueError):
            replace(PermutationLimits(), max_nodes=invalid)
