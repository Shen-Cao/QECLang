from importlib import import_module
from pathlib import Path

import pytest


@pytest.fixture
def campaign(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[2] / "scripts"))
    return import_module("cyclic_quotient.verification")


def test_labeled_physical_elimination_recovers_complete_cosets(campaign):
    from collections import Counter
    _, _, sectors = campaign.setup({"nanoseconds": Counter()}, 3, (0, 1), (0, 2), expand=True)
    for space in sectors.values():
        span = {0}
        for row in space.own:
            span |= {v ^ row for v in span}
        result = {}
        for u in range(1 << space.d):
            for v in range(1 << space.d):
                coord = [hex(u), hex(v)]
                representative = space.canonical_word(coord)
                for stabilizer in span:
                    word = representative ^ stabilizer
                    assert word not in result
                    result[word] = coord
        for word in range(64):
            syndrome, coord = space.decode(word)
            assert (syndrome == 0) == (word in result)
            if not syndrome:
                assert coord == result[word]


def test_first_column_convention_requires_the_a_involution(campaign):
    order, a, b = 7, (0, 1, 3), (0, 4)
    direct = campaign.physical.paper_rows(order, a, b)
    assert direct == campaign.physical.literal_rows(order, [(-i) % order for i in a], b)
    assert direct != campaign.physical.literal_rows(order, a, b)
