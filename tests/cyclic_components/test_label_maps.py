from itertools import combinations

import pytest

from qeclang.algebra.binary import set_bits
from qeclang.algebra.polynomial import WorkLimitExceeded
from qeclang.constructions.cyclic_components import (
    ComponentLimits,
    admit_cyclic_components,
    factor_cyclic_components,
)
from qeclang.experiments.study import _candidate


@pytest.fixture
def relation():
    parent = _candidate([5, 11], [7, 10, 16], 18)
    return admit_cyclic_components(parent, factor_cyclic_components(parent)["certificate"])


def test_shifted_wrapped_labels_and_support_order(relation):
    assert relation.copies == 3 and relation.child_order == 6
    labels = list(range(12))
    assert [relation.embed_label(2, j) for j in labels] == [
        7,
        10,
        13,
        16,
        1,
        4,
        31,
        34,
        19,
        22,
        25,
        28,
    ]
    assert relation.embed(2, [0, 4, 6, 8]) == [1, 7, 19, 31]
    assert relation.project([1, 7, 19, 31]) == [(2, 4), (2, 0), (2, 8), (2, 6)]
    assert relation.embed_label(1, 0, kind="x_check") == 1
    assert relation.embed_label(1, 0, kind="z_check") == 17
    assert relation.project_label(17, kind="z_check") == (1, 0)
    for kind in ("qubit", "x_check", "z_check"):
        local_count = 12 if kind == "qubit" else 6
        for component in range(relation.copies):
            for size in range(4):
                for subset in combinations(range(local_count), size):
                    forward = relation.embed(component, subset, kind=kind)
                    assert forward == sorted(
                        relation.embed_label(component, j, kind=kind) for j in subset
                    )
                    reverse = relation.project(forward, kind=kind)
                    assert sorted(reverse) == [(component, j) for j in subset]


@pytest.mark.parametrize(
    "order, a, b",
    [
        (18, [5, 11], [7, 10, 16]),
        (15, [3, 5, 8], [0, 7]),
        (12, [], [2, 6, 10]),
        (1, [], []),
        (9, [6], [4]),
    ],
)
def test_every_child_row_maps_to_the_original_check_and_label(order, a, b):
    parent = _candidate(a, b, order)
    rel = admit_cyclic_components(parent, factor_cyclic_components(parent)["certificate"])
    actual_parent, actual_child = parent.lower(), rel.child.lower()
    for kind, bound in (("qubit", 2 * order), ("x_check", order), ("z_check", order)):
        pairs = rel.project(tuple(range(bound)), kind=kind)
        assert len(set(pairs)) == bound
        assert [rel.embed_label(c, j, kind=kind) for c, j in pairs] == list(range(bound))
    for kind, child_matrix, parent_matrix in (
        ("x_check", actual_child.hx, actual_parent.hx),
        ("z_check", actual_child.hz, actual_parent.hz),
    ):
        for component in range(rel.copies):
            for j, row in enumerate(child_matrix.rows):
                parent_row = rel.embed_label(component, j, kind=kind)
                mapped = rel.embed(component, list(set_bits(row)))
                assert mapped == list(set_bits(parent_matrix.rows[parent_row]))


def test_mapping_limits_and_empty_or_invalid_physical_labels(relation):
    limits = ComponentLimits(max_map_indices=1)
    parent = _candidate([5, 11], [7, 10, 16], 18)
    rel = admit_cyclic_components(parent, relation.certificate(), limits=limits)
    assert rel.embed(0, [], max_indices=0) == rel.project([], max_indices=0) == []
    for function, cap, args in ((rel.embed, 12, (0,)), (rel.project, 36, ())):
        with pytest.raises(WorkLimitExceeded):
            function(*args, [0, 1])
        assert len(function(*args, [0, 1], max_indices=2)) == 2
        for bad in ([True], [-1], [cap], [0, 0], [1, 0], {0}, iter([0])):
            with pytest.raises(ValueError):
                function(*args, bad, max_indices=2)
    for invalid in (-1, True, 3):
        with pytest.raises(ValueError):
            rel.embed(invalid, [])
    with pytest.raises(ValueError):
        rel.project([], kind="site")
    with pytest.raises(ValueError):
        rel.embed(0, [], max_indices=True)


def test_last_copy_huge_source_with_no_ambient_iteration():
    copies = 1 << 1024
    parent = _candidate(
        [43 + i * copies for i in (0, 13, 14)], [97 + i * copies for i in (0, 1, 3, 4)], 15 * copies
    )
    rel = admit_cyclic_components(parent, factor_cyclic_components(parent)["certificate"])
    large = 15 * copies
    c = copies - 1
    assert rel.embed_label(c, 14) == 42
    assert rel.embed_label(c, 15) == large + copies - 98
    assert rel.embed_label(c, 0, kind="z_check") == copies - 55
    for kind, child_label in (("qubit", 29), ("x_check", 14), ("z_check", 14)):
        assert rel.project_label(rel.embed_label(c, child_label, kind=kind), kind=kind) == (
            c,
            child_label,
        )
