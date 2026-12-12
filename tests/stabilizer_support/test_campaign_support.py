from importlib import import_module
from pathlib import Path

import pytest


@pytest.fixture
def campaign(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[2] / "scripts"))
    return import_module("benchmark_stabilizer_support")


def test_redundant_bell_rows_count_three_signed_stabilizers_on_one_support(campaign):
    case = next(c for c in campaign.cases(()) if c[0] == "bell")
    row = campaign.observe(*case)
    assert row["status"] == "checked", row.get("reason")
    for side in ("left", "right"):
        computed = row["result"][side]
        assert computed["supports"] == [["0x3", 3]]
        assert computed["intersections"] == [[2, 3]]
    assert row["result"]["usage"]["words"] == 2 + 3
    assert row["inspection"]["result_status"] == "unresolved"
    assert all(check["support_sectors"] == 2 for check in row["rotation"])


def test_nonclifford_rotations_mix_pauli_labels_on_the_five_qubit_code(campaign):
    case = next(c for c in campaign.cases(()) if c[0] == "five")
    row = campaign.observe(*case)
    assert row["status"] == "checked", row.get("reason")
    assert row["result"]["left"]["intersections"] == [[3, 90], [4, 15]]
    assert all(check["support_sectors"] == 6 and check["nonzero_coefficients"] > 16 for check in row["rotation"])


def test_only_a_mismatch_certifies_inequivalence(campaign):
    rows = {case[0]: campaign.observe(*case) for case in campaign.cases(())
            if case[0] in ("triples", "inconclusive")}
    assert all(r["status"] == "checked" for r in rows.values())
    assert rows["triples"]["inspection"]["criterion"] == "intersection_histogram"
    assert rows["inconclusive"]["inspection"]["result_status"] == "unresolved"
    controls = list(campaign.controls())
    assert len(controls) == 10 and all(r["status"] == "checked" for r in controls)
