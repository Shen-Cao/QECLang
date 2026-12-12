from importlib import import_module
import json
from pathlib import Path

import pytest

from qeclang.algebra import BinaryMatrix
from qeclang.codes import CSSCode


@pytest.fixture
def script(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "scripts"))
    return import_module("branch_study.pilot")


def _one_check(sector):
    parity, empty = BinaryMatrix((7,), 9), BinaryMatrix((), 9)
    return CSSCode(empty, parity) if sector == "x" else CSSCode(parity, empty)


def _shot(error, correction, *, sector="x", status="osd0"):
    syndrome = {"sx": "0x0", "sz": "0x0"}
    syndrome["sz" if sector == "x" else "sx"] = "0x1"
    observed = {"syndrome": syndrome, "outcome": "success" if error == correction else "logical_failure",
                "validated_correction": {"x": "0x0", "z": "0x0", sector: hex(correction)},
                "residual": {"x": "0x0", "z": "0x0", sector: hex(error ^ correction)}}
    terms = {s: {"status": status if s == sector else "converged"} for s in ("x", "z")}
    return {"trial": {"source": observed, "target": observed}, "decoding": {"source": terms, "target": terms}}


@pytest.mark.parametrize("sector", ["x", "z"])
def test_gains_losses_and_ties_use_the_corresponding_syndrome(script, sector):
    shots = [_shot(1, 7, sector=sector), _shot(7, 7, sector=sector), _shot(2, 2, sector=sector),
             _shot(1, 7, sector=sector, status="converged")]
    row = script.evaluate(_one_check(sector), "target", shots, 6)
    assert row["baseline_failures"] == row["refined_failures"] == 2
    assert row["gained"] == row["lost"] == 1
    stats = row["sectors"][sector]
    assert stats["found"] == 3 and stats["ties"] == 1 and stats["replaced"] == 2
    assert stats["nodes"] == row["nodes"]


def test_interrupted_search_retains_original_correction(script, monkeypatch):
    monkeypatch.setattr(script, "MAX_NODES", 1)
    row = script.evaluate(_one_check("x"), "source", [_shot(1, 7)], 6)
    assert row["nodes"] == row["sectors"]["x"]["budget_exhausted"] == 1
    assert row["net_recoveries"] == 0 and row["refined_failures"] == 1


def test_pilot_tie_selects_the_smallest_shared_radius(script, monkeypatch):
    code = _one_check("x")
    monkeypatch.setattr(script, "_load", lambda *_: (code, code, [_shot(1, 7)], {"trials": 1}))
    result = script.pilot(None, None)
    assert [r["net_recoveries"] for r in result["radii"]] == [2, 2, 2, 2]
    assert result["selected_max_weight"] == 6


def test_incomplete_input_releases_no_selection(script, tmp_path, capsys):
    campaign = tmp_path / "campaign.jsonl"
    campaign.write_text("")
    assert script.main([str(campaign), str(tmp_path), "--smoke"]) == 2
    error = json.loads(capsys.readouterr().out)
    assert error["status"] == "refused" and "selected_max_weight" not in error
