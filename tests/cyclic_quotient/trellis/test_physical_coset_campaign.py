from collections import Counter
from importlib import import_module
from itertools import combinations
from pathlib import Path

import pytest


@pytest.fixture
def campaign(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[3] / "scripts"))
    return import_module("cyclic_quotient.coset_trial")


def test_gray_minimum_matches_independent_physical_support_layers(campaign):
    _, _, spaces = campaign.setup({"nanoseconds": Counter()}, 4, (0, 2), (0, 2), expand=True)
    for space in spaces.values():
        coords = ["0x1", "0x2"]
        observed = campaign.gray_minimum(space, coords)
        candidates = (sum(1 << i for i in s) for w in range(9) for s in combinations(range(8), w))
        first = next(word for word in candidates if space.decode(word) == (0, coords))
        assert observed["minimum"] == first.bit_count()
        assert observed["distinct_boundaries"] == 1 << space.rank


def test_zero_dimensional_code_has_no_finite_distance(campaign):
    row = campaign.measure_source("small", 3, (0,), (1,))
    assert row["status"] == "checked" and row["reader"]["k"] == 0
    assert row["distance"]["lower"] is row["distance"]["upper"] is row["distance"]["minimum"] is None
    assert all(c["reader"]["minimum"] == 0 for c in row["classes"])
