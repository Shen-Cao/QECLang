import json

import pytest

from qeclang.cli import main
from qeclang.commands import simplex_gap


def _posterior(capsys, path, *options, m=2, a=1, d=4, code=0):
    args = ("simplex-gap", "posterior", "--m", m, "--numerator", a, "--denominator", d,
            *options, path)
    assert main(list(map(str, args))) == code
    wire = capsys.readouterr().out
    row = json.loads(wire)
    assert wire == json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n"
    return row


def test_posterior_distinguishes_map_and_minimum_weight(capsys, tmp_path):
    path = tmp_path / "sx.json"
    path.write_bytes(b"[0,2,4,6]")
    row = _posterior(capsys, path, "--length", 3, m=3)
    assert row["schema"] == "qeclang.simplex_posterior.v1" and row["status"] == "exact"
    assert row["label"] == 0 and row["strict_reversal"] is True
    assert row["map_labels"] == [0] and row["minimum_labels"] == [5]
    assert row["masses"][0] == 17_069_126_713_344
    assert row["masses"][5] == 14_509_366_050_816
    assert len(row["correction"]) == row["class_minima"][0] == 4

    path.write_bytes(b'{"sx":[0,2,4,6]}')
    assert row == _posterior(capsys, path, "--length", 3, m=3)
    assert main(["simplex-gap", "decode", "--method", "trellis", "--m", "3",
                 "--length", "3", str(path)]) == 0
    minimum = json.loads(capsys.readouterr().out)
    assert minimum["schema"] == "qeclang.simplex_trellis.v1"
    assert minimum["optimal_labels"] == [5] and len(minimum["correction"]) == 3


def test_default_length_uniform_tie_and_file_budget(capsys, tmp_path):
    path = tmp_path / "sx.json"
    path.write_bytes(b"[0]")
    row = _posterior(capsys, path, "--max-input-bytes", 3, "--max-mass-bits", 8, a=3, d=6)
    assert row["length"] == 2 and row["probability"] == [1, 2]
    assert row["masses"] == [8]*4
    assert row["map_labels"] == [0, 1, 2, 3]
    for flag, value in (("--max-input-bytes", 2), ("--max-mass-bits", 7)):
        short = _posterior(capsys, path, flag, value, a=3, d=6, code=2)
        assert short["status"] == "budget_exhausted"


@pytest.mark.parametrize("a,observed,impossible,label", [(0, "[]", "[1]", 0), (1, "[1]", "[]", 3)])
def test_deterministic_noise_and_impossible_observation(capsys, tmp_path, a, observed, impossible, label):
    path = tmp_path / "sx.json"
    path.write_text(observed)
    scale = 2**63 - 1
    row = _posterior(capsys, path, "--length", 3, "--max-mass-bits", 10, a=a*scale, d=scale)
    assert row["status"] == "exact" and row["map_labels"] == [label]
    assert row["masses"][label] == sum(row["masses"]) == 1
    path.write_text(impossible)
    row = _posterior(capsys, path, "--length", 3, a=a, d=1)
    assert row["status"] == "impossible_observation"
    assert row["masses"] == [0]*4 and row["map_labels"] == []
    assert row["syndrome_probability"] == [0, 1]
    assert row["correction"] is row["label"] is row["map_success"] is None


def test_preflight_refuses_unadmitted_products_before_read(capsys, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("read an unadmitted syndrome")

    monkeypatch.setattr(simplex_gap, "load_json", forbidden)
    for flag in ("--max-sites", "--max-states", "--max-work", "--max-bits", "--max-mass-bits"):
        short = _posterior(capsys, "unused", flag, 0, code=2)
        assert short["status"] == "budget_exhausted" and "masses" not in short
    huge = _posterior(capsys, "unused", m=1 << 90, code=2)
    assert huge["status"] == "budget_exhausted"
    for flag, value in (("--max-work", -1), ("--max-bits", "true"), ("--max-mass-bits", 4097)):
        assert _posterior(capsys, "unused", flag, value, code=2)["status"] == "invalid_request"


@pytest.mark.parametrize("a,d", [("true", 4), (1.0, 4), (-1, 2), (0, 0), (3, 2), (1, 2**63)])
def test_invalid_probability(capsys, tmp_path, a, d):
    path = tmp_path / "sx.json"
    path.write_bytes(b"[]")
    assert _posterior(capsys, path, a=a, d=d, code=2)["status"] == "invalid_request"


@pytest.mark.parametrize("raw", [
    '{"sx":[],"extra":0}', '{"sx":[],"sx":[0]}', '{"sx":null}', "[true]", "[1.0]", "[NaN]",
    "[1,0]", "[0,0]", "[2]",
])
def test_strict_syndrome_input(capsys, tmp_path, raw):
    path = tmp_path / "sx.json"
    path.write_text(raw)
    assert _posterior(capsys, path, code=2)["status"] == "invalid_request"
