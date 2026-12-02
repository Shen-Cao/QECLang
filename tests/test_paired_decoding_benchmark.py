import importlib.util
import json
from pathlib import Path

import pytest

from qeclang.catalog.published_bb import build_published_bb


@pytest.fixture
def campaign():
    path = Path(__file__).parents[1] / "scripts/benchmark_paired_decoding.py"
    spec = importlib.util.spec_from_file_location("paired_decoding_benchmark", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_driver_emits_complete_smoke_protocol_and_known_controls(campaign, capsys):
    assert campaign.main(["--smoke"]) == 0
    header, *rows, summary = map(json.loads, capsys.readouterr().out.splitlines())
    assert summary["valid_campaign"]
    assert set(header["seeds"]).isdisjoint(campaign.PRIMARY_SEEDS)
    source = build_published_bb("bb_72").lower()
    restored, _ = campaign.presentation_pair(campaign.presentation_pair(source, mix=True)[0], mix=True)
    assert (restored.hx, restored.hz) == (source.hx, source.hz)
    assert header["locality"]["source"]["max_check_weight"] == 6
    assert header["locality"]["target"]["max_check_weight"] > 6
    comparisons = [row for row in rows if row["case"] == "mixed_generators"]
    assert [(row["p"], row["seed"]) for row in comparisons] == list(
        zip(campaign.PROBABILITIES, campaign.SMOKE_SEEDS, strict=True))
    for row in comparisons:
        assert row["trials"] == 8
        for costs in row["cost"].values():
            assert costs["calls"] == 8
            assert sum(costs["status"]["x"].values()) == sum(costs["status"]["z"].values()) == 8
    controls = {row["case"]: row for row in rows if row["case"] in header["all_i_controls"]}
    for label, outcome in (("zero", "success"), ("stabilizer", "success"),
                           ("logical", "logical_failure"), ("wrong_syndrome", "decoder_failure")):
        assert controls[label]["result"]["outcomes"]["success"][outcome] == 1


def test_decoder_exception_retains_condition_and_incomplete_call_counts(campaign, monkeypatch):
    source = build_published_bb("bb_72").lower()
    target, relation = campaign.presentation_pair(source, mix=True)

    def fail(*args, **kwargs):
        raise ArithmeticError("controlled observation failure")

    monkeypatch.setattr(campaign.CSSBPDecoder, "decode", fail)
    row = campaign.observe("mixed_generators", source, target, relation, .05, 17, 8)
    assert row["status"] == "error" and row["result"] is None
    assert row["error"] == {"type": "ArithmeticError", "reason": "controlled observation failure"}
    assert row["cost"]["source"]["calls"] == 1 and row["cost"]["target"]["calls"] == 0
