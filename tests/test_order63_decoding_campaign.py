from hashlib import sha256
from importlib import import_module
import json
from pathlib import Path

import pytest


@pytest.fixture
def campaign(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "scripts"))
    return import_module("benchmark_order63_decoding")


def test_smoke_records_and_audits_each_trial(campaign, tmp_path, capsys):
    directory = tmp_path / "transcripts"
    command = ["--smoke", "--output-dir", str(directory)]
    assert campaign.main(command) == 0
    protocol, *rows, summary = map(json.loads, capsys.readouterr().out.splitlines())
    assert summary["valid_campaign"] and len(rows) == 6
    assert len(summary["effects_target_minus_source"]) == 4
    assert (protocol["source"]["k"], protocol["target"]["k"]) == (28, 30)
    assert protocol["bp_options"]["max_osd_bits"] == 8001
    assert protocol["confidence"] == 0.9875
    observed = {r["seed"] for r in rows}
    assert len(observed) == 6 and observed.isdisjoint((*campaign.PRIMARY_SEEDS, *campaign.IDENTITY_SEEDS))
    assert [r["p"] for r in rows if r["case"] == "comparison"] == [0.01, 0.03, 0.05, 0.07]
    for row in rows:
        assert row["audit"]["outcomes"] == row["result"]["outcomes"]
        assert row["audit"]["stream_sha256"] == row["result"]["stream_sha256"]
        if row["case"].startswith("identity"):
            assert row["audit"]["first_discordance"] is None
        transcript = row["transcript"]
        payload = (directory / transcript["file"]).read_bytes()
        assert sha256(payload).hexdigest() == transcript["sha256"] and len(payload) == transcript["bytes"]
        shots = list(map(json.loads, payload.splitlines()))
        assert [s["trial"]["trial_index"] for s in shots] == list(range(8))
        for arm in ("source", "target"):
            costs = row["cost"][arm]
            assert costs["calls"] == 8
            for sector in ("x", "z"):
                parts = [s["decoding"][arm][sector] for s in shots]
                assert sum(p["iterations"] for p in parts) == costs["iterations"][sector]
                assert sum(costs["status"][sector].values()) == 8
                assert "fallback_limit" not in costs["status"][sector]
    with pytest.raises(SystemExit):
        campaign.main(command)


def test_extraneous_transcript_row_is_refused(campaign, tmp_path):
    source, _ = campaign.presentation(campaign.SOURCE, 28)
    target, _ = campaign.presentation(campaign.TARGET, 30)
    row = campaign.observe(tmp_path, "comparison", source, target, 0.01, campaign.SMOKE_SEEDS[0], 2)
    assert row["status"] == "complete"
    path = tmp_path / row["transcript"]["file"]
    observed = []
    assert campaign.inspect_file(path, source, target, row, campaign.LIMITS, observe=observed.append) == row["audit"]
    assert observed == list(map(json.loads, path.read_bytes().splitlines()))
    with path.open("ab") as stream:
        stream.write(b"{}\n")
    with pytest.raises(ValueError):
        campaign.inspect_file(path, source, target, row, campaign.LIMITS)


@pytest.mark.parametrize("case,expected", [
    ("identity_source", "identity control"), ("comparison", "invalid termination"),
    ("missing_correction", "accepted correction"),
])
def test_per_shot_checks_reject_changed_decoder_metadata(campaign, tmp_path, case, expected):
    source, _ = campaign.presentation(campaign.SOURCE, 28)
    target, _ = campaign.presentation(campaign.TARGET, 30)
    if case.startswith("identity"):
        target = source
    row = campaign.observe(tmp_path, case, source, target, 0.01, campaign.SMOKE_SEEDS[0], 1)
    assert row["status"] == "complete"
    path = tmp_path / row["transcript"]["file"]
    shot = json.loads(path.read_bytes())
    if case == "missing_correction":
        shot["trial"]["source"]["validated_correction"] = None
    else:
        shot["decoding"]["source"]["x"] = {"status": "osd0", "iterations": 0}
    path.write_bytes((json.dumps(shot, sort_keys=True, separators=(",", ":"))+"\n").encode())
    observed = []
    with pytest.raises(ValueError, match=expected):
        campaign.inspect_file(path, source, target, row, campaign.LIMITS, observe=observed.append)
    assert not observed


def test_decoder_exception_records_the_interruption(campaign, tmp_path, monkeypatch):
    def fail(*args):
        raise ArithmeticError("controlled decoder interruption")

    source, _ = campaign.presentation(campaign.SOURCE, 28)
    target, _ = campaign.presentation(campaign.TARGET, 30)
    monkeypatch.setattr(campaign.MeasuredBP.__base__, "decode", fail)
    row = campaign.observe(tmp_path, "comparison", source, target, 0.03, campaign.SMOKE_SEEDS[1], 8)
    assert row["status"] == "error" and row["result"] is row["audit"] is None
    assert row["cost"]["source"]["calls"] == 1 and row["cost"]["target"]["calls"] == 0
    assert row["transcript"]["rows"] == 0
