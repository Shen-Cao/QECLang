from collections import Counter
from importlib import import_module
from pathlib import Path

import pytest


@pytest.fixture
def campaign(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[3] / "scripts"))
    return import_module("cyclic_quotient.distance_trial")


def test_physical_shift_has_mixed_periods_when_x_plus_one_is_repeated(campaign):
    _, _, spaces = campaign.setup({"nanoseconds": Counter()}, 6, (0, 4), (0, 1, 2, 3), expand=True)
    partition = campaign.oracle.partition(spaces["z"])
    assert Counter(map(len, partition.values())) == {1: 3, 2: 6}
    assert {e for members in partition.values() for e in members} == set(range(1, 16))
    assert all(representative == min(members) for representative, members in partition.items())


def test_physically_distinct_sector_labels_can_share_the_same_distance(campaign):
    _, _, spaces = campaign.setup({"nanoseconds": Counter()}, 7, (0, 4, 6), (0, 2, 3, 4), expand=True)
    mapping = campaign.oracle.sector_duality(spaces)
    assert set(mapping) == set(range(1, 64)) and mapping != list(range(1, 64))
    minima = {s: campaign.oracle.physical_distances(space, s) for s, space in spaces.items()}
    assert minima["x"]["distance"] == minima["z"]["distance"] == 3
    for x, z in enumerate(mapping, 1):
        assert minima["x"]["weights"][x] == minima["z"]["weights"][z]
