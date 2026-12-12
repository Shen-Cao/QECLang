from importlib import import_module
from pathlib import Path

import pytest


@pytest.fixture
def campaign(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "scripts"))
    return import_module("benchmark_cyclic_low_weight")


def test_pair_and_triple_boundary_oracles(campaign):
    pair = campaign.reference(*campaign.PAIR)
    assert pair["method"] == "direct" and pair["k"] == 2
    assert pair["supports_per_sector"] == [12, 66, 220]
    triple = campaign.reference(*campaign.TRIPLE)
    assert triple["method"] == "syndrome_index" and triple["k"] == 4
    for s in ("x", "z"):
        assert pair[s]["stabilizer"] == [0, 3, 0]
        assert pair[s]["logical"] == [0, 0, 14]
        assert triple[s]["stabilizer"] == [0, 0, 4]
        assert triple[s]["logical"] == [0, 0, 0]


def test_indexed_check_counts_all_zero_column_triples(campaign):
    case = campaign.reference(7, (), ())
    assert case["k"] == 14
    for s in ("x", "z"):
        assert case[s]["logical"] == [14, 91, 364]
        assert case[s]["stabilizer"] == [0, 0, 0]


def test_a2_uses_published_first_columns_and_checks_physical_upper(campaign):
    spec = next(row for row in campaign.specimens() if row[2] and row[2][0] == "A2")
    record = campaign.observe(*spec)
    assert record["status"] == "checked", record
    assert record["physical"]["k"] == 28
    assert record["physical"]["z"]["minimum_through_three"] is None
    assert record["inspection"]["lower_bound"] == 4
    assert len(record["physical_upper_sites"]) == 20


def test_controls_include_independent_reader_refusal(campaign):
    rows = {row["case"]: row for row in campaign.controls()}
    assert len(rows) == 12 and all(row["status"] == "checked" for row in rows.values())
    assert rows["reader_refusal"]["inspection"]["status"] == "budget_exhausted"
