from hashlib import sha256
from importlib import import_module
import json
from pathlib import Path

import pytest


@pytest.fixture
def driver(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1]/"scripts"))
    return import_module("branch_study.__main__")


def _run(driver, capsys, path, *args, status=0):
    assert driver.main(["--output-dir", str(path), "--smoke", *args]) == status
    return [json.loads(line) for line in capsys.readouterr().out.splitlines()]


def test_smoke_replays_all_corrections_and_recomputes_eight_contrasts(driver, capsys, tmp_path):
    path = tmp_path/"transcripts"
    header, *conditions, summary = _run(driver, capsys, path)
    assert header["mode"] == "smoke"
    assert summary["valid_campaign"] and len(conditions) == 4
    assert len(header["seeds"]) == 2
    assert header["control"]["refined_z_weight"] == 6
    assert header["branch"]["max_weight"] == 9 and header["branch"]["max_nodes"] == 1024
    assert header["confidence"] == .994 and 8*(1-header["confidence"]) < .05
    assert {r["p"] for r in summary["comparisons"]} == {.05, .07}
    assert sum(len(r["effects"]) for r in summary["comparisons"]) == header["effect_count"] == 8
    for record in conditions:
        contents = (path/record["file"]).read_bytes()
        assert len(contents) == record["bytes"]
        assert sha256(contents).hexdigest() == record["sha256"]
        assert record["audit"]["status"] == "checked"
        assert all(arm["calls"] == 8 for arm in record["cost"].values())
        for sector in record["sectors"].values():
            assert sector["converged"] + sector["osd0"] == 8
            assert sector["found"] + sector["budget_exhausted"] + sector["weight_limit"] == sector["osd0"]
        paired = next(row for row in summary["comparisons"] if row["p"] == record["p"])
        assert record["statistics"] == paired["effects"][record["case"]+"_refinement"]
        assert record["audit"]["stream_sha256"] == paired["stream_sha256"]
    _, *audits, replay = _run(driver, capsys, path, "--inspect")
    assert replay["comparisons"] == summary["comparisons"]
    for old, new in zip(conditions, audits, strict=True):
        assert new["cost"] is None and new["production_ns"] is None
        assert old["audit"] == new["audit"] and old["sectors"] == new["sectors"]
    assert not _run(driver, capsys, path, status=2)[-1]["valid_campaign"]
    (path/conditions[0]["file"]).write_bytes(b"{}\n")
    assert not _run(driver, capsys, path, "--inspect", status=2)[-1]["valid_campaign"]


def test_held_out_design_uses_distinct_streams_and_frozen_controls(driver):
    old = import_module("benchmark_order63_decoding")
    settings = driver.design(False)
    previous = (*old.PRIMARY_SEEDS, *old.SMOKE_SEEDS, *old.IDENTITY_SEEDS, *old.SMOKE_IDENTITY_SEEDS)
    assert len(set(settings["seeds"])) == 2 and settings["trials"] == 2000
    assert set(settings["seeds"]).isdisjoint((*previous, *driver.design(True)["seeds"]))
    assert settings["baseline"] == old.BP_OPTIONS and settings["control"]["zero_budget"] == "budget_exhausted"


def test_incomplete_production_cannot_emit_effects(driver, capsys, monkeypatch, tmp_path):
    def aborted(*_):
        raise OSError("interrupted transcript")

    monkeypatch.setattr(driver, "condition", aborted)
    _, summary = _run(driver, capsys, tmp_path/"shots", status=2)
    assert summary["error"] == "OSError" and not summary["valid_campaign"]
    assert "comparisons" not in summary


def test_changed_source_invalidates_completed_trials(driver, capsys, monkeypatch, tmp_path):
    digests = iter(({"sources": {"file": "a"}}, {"sources": {"file": "b"}}))
    monkeypatch.setattr(driver, "provenance", lambda: next(digests))
    _, *rows, summary = _run(driver, capsys, tmp_path/"shared", status=2)
    assert len(rows) == 4
    assert not summary["valid_campaign"] and "comparisons" not in summary


def test_different_bp_decisions_cannot_be_treated_as_branch_effects(driver):
    from dataclasses import replace

    from qeclang.algebra import BinaryMatrix
    from qeclang.decoding import BPBranchDecoder

    production = import_module("branch_study.production")
    refined = BPBranchDecoder(BinaryMatrix((7,), 3), max_iterations=0, max_weight=2).decode(1)
    wrong = replace(refined.baseline, iterations=1)
    with pytest.raises(ArithmeticError, match="must agree"):
        production._sector(wrong, refined)
