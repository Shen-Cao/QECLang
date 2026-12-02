from importlib import import_module
from pathlib import Path

import pytest


@pytest.fixture
def oracle(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "scripts"))
    return import_module("product_logical_oracle")


def test_literal_double_cover_and_half_join_agree_with_all_masks(oracle):
    data = oracle.physical_group((2, 2), ((1, 0), (0, 1)), ((0, 1), (1, 1)))
    for same in (data["hx"], data["hz"]):
        cycles = [w for w in range(256) if all(not (w & row).bit_count() % 2 for row in same)]
        for op in range(256):
            candidates = [w.bit_count() for w in cycles if (op & w).bit_count() % 2]
            if candidates:
                assert oracle.min_odd_cycle(same, op)["weight"] == oracle.half_join(same, op)["weight"] == min(candidates)


def test_lexicographic_cosets_cannot_be_labeled_by_coordinatewise_remainders(oracle):
    data = oracle.physical_group((4, 4), ((0, 0), (1, 1)), ((0, 0), (1, 1)))
    assert data["radix"] == [1, 4] and data["anchors"] == [(0, j) for j in range(4)]
    assert data["which"][(1, 1)] == 0 and data["which"][(1, 2)] == 1
    assert data["naive_vertex_errors"] == 12
