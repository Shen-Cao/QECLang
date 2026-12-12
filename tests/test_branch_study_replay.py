"""Standalone BP and binary-search replay on small synthetic presentations."""
from dataclasses import replace
from hashlib import sha256
from importlib import import_module
import json
from pathlib import Path

import pytest

from qeclang.algebra import BinaryMatrix as M
from qeclang.codes import CSSCode
from qeclang.decoding import BranchDecoder, CSSBPBranchDecoder
from qeclang.decoding.matched import MatchedDecodingLimitExceeded, MatchedDecodingLimits


@pytest.fixture
def study(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "scripts"))
    return import_module("branch_study.production"), import_module("branch_study.replay")


def _fixture(study, tmp_path, *, checks=(13, 14), n=4, weight=2, nodes=24):
    producer, _ = study
    path = tmp_path / "toy.jsonl"
    code = CSSCode(M((), n), M(checks, n))
    shape = dict(max_variables=n, max_checks=len(checks), max_edges=16)
    options = dict(probability=.42, trials=32, seed=-7, limits=MatchedDecodingLimits(),
                   bp_options=dict(max_iterations=0, fallback="osd0", max_osd_bits=80, **shape),
                   branch_options=dict(max_weight=weight, max_nodes=nodes, max_bits=2048, **shape))
    result = producer.produce(path, code, confidence=.95, **options)
    return path, code, options, result


def _lines(path):
    return [json.loads(line) for line in path.read_bytes().splitlines()]


def _write(path, rows):
    path.write_bytes(b"".join((json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")
                              for row in rows))


def test_separate_replay_recovers_all_calls_and_whole_stream(study, tmp_path, monkeypatch):
    path, code, options, original = _fixture(study, tmp_path)
    calls = []
    solve = BranchDecoder.decode

    def record(self, syndrome):
        calls.append(syndrome)
        return solve(self, syndrome)

    monkeypatch.setattr(BranchDecoder, "decode", record)
    monkeypatch.setattr(CSSBPBranchDecoder, "decode", lambda *a: pytest.fail("used combined decoder"))
    result = study[1].replay(path, code, **options)
    assert result["bytes"] == original["bytes"] == path.stat().st_size
    assert result["sha256"] == original["sha256"] == sha256(path.read_bytes()).hexdigest()
    for key in ("trials", "stream_sha256", "outcomes", "first_discordance", "arm_outcomes"):
        assert result["audit"][key] == original["result"][key]
    assert result["sectors"]["x"] == dict(converged=14, osd0=18, iterations=0, found=18,
                                           weight_limit=0, budget_exhausted=0, replaced=7, nodes=36, peak_nodes=2)
    assert result["sectors"]["z"] == dict(converged=32, osd0=0, iterations=0, found=0,
                                           weight_limit=0, budget_exhausted=0, replaced=0, nodes=0, peak_nodes=0)
    assert len(calls) == 18


def test_equal_weight_with_a_different_solution_retains_osd(study, tmp_path):
    path, code, options, _ = _fixture(study, tmp_path, n=5, checks=(3, 5, 9))
    ties = [r for r in _lines(path) if r["trial"]["source"]["syndrome"]["sz"] == "0x3"]
    assert len(ties) == 4
    for row in ties:
        assert row["sectors"]["x"]["search"]["error"] == "0x9"
        assert row["trial"]["target"]["validated_correction"]["x"] == "0x6"
    assert study[1].replay(path, code, **options)["sectors"]["x"]["replaced"] == 1


@pytest.mark.parametrize("caps,status", [
    (dict(nodes=0), "budget_exhausted"), (dict(weight=0), "weight_limit"),
])
def test_refused_search_preserves_every_baseline(study, tmp_path, caps, status):
    path, code, options, _ = _fixture(study, tmp_path, **caps)
    result = study[1].replay(path, code, **options)
    assert result["sectors"]["x"][status] == 18
    assert result["sectors"]["x"]["replaced"] == 0
    assert result["audit"]["first_discordance"] is None


@pytest.mark.parametrize("arm", ["source", "target"])
def test_equally_successful_correction_cannot_replace_recorded_decision(study, tmp_path, arm):
    path, code, options, _ = _fixture(study, tmp_path)
    rows = _lines(path)
    last = rows[-1]["trial"][arm]
    # A stabilizer translate has the same syndrome, residual class and outcome.
    for key in ("validated_correction", "residual"):
        last[key]["z"] = hex(int(last[key]["z"], 16) ^ 13)
    _write(path, rows)
    with pytest.raises(ValueError, match="correction differs"):
        study[1].replay(path, code, **options)


@pytest.mark.parametrize("change", [
    lambda s: s.update(baseline="converged"), lambda s: s.update(iterations=False),
    lambda s: s.update(replaced=int(s["replaced"])), lambda s: s.update(extra=None),
    lambda s: s["search"].update(status="budget_exhausted"),
    lambda s: s["search"].update(nodes=0), lambda s: s["search"].update(weight=True),
    lambda s: s["search"].update(error="0x0"), lambda s: s.update(search=None),
])
def test_every_recorded_sector_field_is_recomputed(study, tmp_path, change):
    path, code, options, _ = _fixture(study, tmp_path)
    rows = _lines(path)
    change(next(row["sectors"]["x"] for row in rows if row["sectors"]["x"]["search"]))
    _write(path, rows)
    with pytest.raises(ValueError, match="sector decision"):
        study[1].replay(path, code, **options)


def test_canonical_encoding_and_exact_trial_count(study, tmp_path):
    path, code, options, _ = _fixture(study, tmp_path)
    raw = path.read_bytes()
    for invalid in (b"", raw[:-1], raw + b"\n", b" " + raw, b"x" * 16385, b'{"trial":0,' + raw[1:]):
        path.write_bytes(invalid)
        with pytest.raises(ValueError):
            study[1].replay(path, code, **options)


def test_seed_iteration_limit_and_unsupported_policies(study, tmp_path):
    path, code, options, _ = _fixture(study, tmp_path)
    replay = study[1].replay
    with pytest.raises(ValueError, match="seeded"):
        replay(path, code, **{**options, "seed": -8})
    with pytest.raises(ValueError, match="unpinned"):
        replay(path, code, **{**options, "probability": 0})
    with pytest.raises(MatchedDecodingLimitExceeded, match="max_iterations"):
        replay(path, code, **{**options, "limits": replace(options["limits"], max_iterations=0),
                              "bp_options": dict(options["bp_options"], max_iterations=1)})
    with pytest.raises(ValueError, match="successful"):
        replay(path, code, **{**options, "bp_options": dict(options["bp_options"], max_osd_bits=0)})
