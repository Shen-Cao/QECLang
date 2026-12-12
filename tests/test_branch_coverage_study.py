"""Smoke-only controls for the offline comparison of branch bounds."""
from contextlib import redirect_stdout
from dataclasses import replace
from hashlib import sha256
from importlib import import_module
import json
from pathlib import Path
from shutil import copytree

import pytest

from qeclang.algebra import BinaryMatrix
from qeclang.decoding import BranchDecoder


@pytest.fixture(scope="module")
def smoke(tmp_path_factory):
    with pytest.MonkeyPatch.context() as patch:
        patch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
        study = import_module("branch_study.coverage")
        driver = import_module("branch_study.__main__")
        root = tmp_path_factory.mktemp("coverage")
        path, directory = root / "study.jsonl", root / "transcripts"
        with path.open("w", encoding="ascii", newline="\n") as stream, redirect_stdout(stream):
            assert driver.main(["--smoke", "--output-dir", str(directory)]) == 0
        yield study, path, directory


def _save(path, rows):
    path.write_bytes(b"".join((json.dumps(r, sort_keys=True) + "\n").encode("ascii") for r in rows))
    return path


def test_smoke_rechecks_every_stall_and_every_block(smoke, capsys):
    study, path, directory = smoke
    assert study.main([str(path), str(directory), "--smoke"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["status"] == "checked" and report["bp_osd_replayed"] and not report["fresh_samples"]
    assert report["campaign_sha256"] == sha256(path.read_bytes()).hexdigest()
    assert len(report["conditions"]) == 4
    for row in report["conditions"]:
        assert row["searches"] == sum(counts["osd0"] for counts in row["sectors"].values())
        assert row["trials"] == 8 and row["coverage"]["nodes"] <= row["packing"]["nodes"]
        assert row["packing"]["payload_bits"] == 19726 and row["coverage"]["payload_bits"] == 22309
        assert row["packing_failures"] - row["coverage_failures"] == row["gained"] - row["lost"]
        for policy in ("packing", "coverage"):
            counts = row[policy]
            assert counts["cpu_ns"] >= 0 and counts["peak_nodes"] <= 1024
            assert counts["gained"] - counts["lost"] == row["baseline_failures"] - counts["failures"]
        for status, changes in row["transitions"].items():
            assert sum(changes.values()) == row["packing"][status]
            if status != "budget_exhausted":
                assert changes[status] == row["packing"][status]
    assert any(r["transitions"]["budget_exhausted"]["found"] for r in report["conditions"])


def test_refuses_changed_transcripts_even_with_updated_smoke_digest(smoke, tmp_path, capsys):
    study, path, directory = smoke
    local = copytree(directory, tmp_path / "data")
    rows = list(map(json.loads, path.read_bytes().splitlines()))
    record = rows[1]
    transcript = local / record["file"]
    log = transcript.read_bytes().splitlines(keepends=True)
    first = json.loads(log[0])
    first["sectors"]["x"]["iterations"] += 1
    log[0] = (json.dumps(first, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")
    changed = b"".join(log)
    transcript.write_bytes(changed)
    with pytest.raises(ValueError, match="size or digest"):
        study.analyze(path, local, smoke=True)
    record.update(bytes=len(changed), sha256=sha256(changed).hexdigest())
    forged = _save(tmp_path / "changed.jsonl", rows)
    assert study.main([str(forged), str(local), "--smoke"]) == 2
    answer = json.loads(capsys.readouterr().out)
    assert answer["status"] == "refused" and "conditions" not in answer


@pytest.mark.parametrize("edit", ["filename", "duplicate", "trials", "failed", "extra", "oversized"])
def test_campaign_cannot_choose_inputs_or_increase_work(smoke, tmp_path, edit):
    study, path, directory = smoke
    rows = list(map(json.loads, path.read_bytes().splitlines()))
    if edit == "filename":
        rows[1]["file"] = "../another.jsonl"
    elif edit == "duplicate":
        rows[2] = rows[1]
    elif edit == "trials":
        rows[0]["trials"] = 2000
    elif edit == "failed":
        rows[-1]["valid_campaign"] = False
    elif edit == "extra":
        rows.append(rows[-1])
    else:
        rows[0]["padding"] = "x" * 65_536
    with pytest.raises(ValueError):
        study.analyze(_save(tmp_path / "invalid.jsonl", rows), directory, smoke=True)


def test_ties_keep_osd0_and_both_bounds_must_find_the_same_first_word(smoke, monkeypatch):
    study, _, _ = smoke
    decoders = {name: BranchDecoder(BinaryMatrix((3,), 2), max_weight=1, bound=name)
                for name in ("packing", "coverage")}
    original = {"validated_correction": {"z": "0x2"}, "syndrome": {"sx": "0x1"}}
    recorded = dict(status="found", nodes=2, weight=1, error="0x1")
    decision = dict(baseline="osd0", iterations=30, replaced=False, search=recorded)
    row = {"sectors": {"z": decision}, "trial": {"source": original, "target": original}}
    totals = study._sector_totals(decoders)
    chosen = study._sector(row, "z", decoders, totals, tuple(decoders))
    assert chosen == {"packing": 2, "coverage": 2}
    assert all(totals[name]["ties"] == 1 and totals[name]["replaced"] == 0 for name in decoders)
    recorded["nodes"] += 1
    with pytest.raises(ValueError, match="packing solve"):
        study._sector(row, "z", decoders, totals, tuple(decoders))
    recorded["nodes"] -= 1
    answer = decoders["packing"].decode(1)
    monkeypatch.setattr(decoders["coverage"], "decode", lambda syndrome: replace(answer, error=2))
    with pytest.raises(ArithmeticError, match="changed a completed answer"):
        study._sector(row, "z", decoders, totals, tuple(decoders))
