from fractions import Fraction
import json

import pytest

from qeclang.cli import main
from qeclang.commands import simplex_gap
from qeclang.decoding.simplex import simplex_spectra


def _run(capsys, path, *options, m=3, code=0):
    args = ("simplex-gap", "envelope", "--m", m, *options, path)
    assert main(list(map(str, args))) == code
    wire = capsys.readouterr().out
    result = json.loads(wire)
    assert wire == json.dumps(result, sort_keys=True, separators=(",", ":")) + "\n"
    return result


@pytest.mark.parametrize("syndrome,left,right,pairs", [
    ([1, 3, 7, 9], [[3], [4], [1, 5]], [[7]], 3),
    ([0, 2, 4, 6], [[5], [0]], [[7]], 1),
    ([0, 1, 2, 3, 4, 6, 9], [[1], [2]], [[3], [4]], 2),
])
def test_envelope_switches_and_combined_limits(capsys, tmp_path, syndrome, left, right, pairs):
    path = tmp_path / "sx.json"
    path.write_text(json.dumps({"sx": syndrome}))
    args = (path, "--length", 3)
    spectrum = simplex_spectra(3, syndrome, 3)
    record = _run(capsys, *args)
    assert record["schema"] == "qeclang.posterior_envelope.v1"
    assert all(record[k] == spectrum[k] for k in ("m", "length", "n", "syndrome"))
    assert record["spectrum_work"] == spectrum["work"]
    assert record["pairs"] == pairs
    assert record["status"] == "complete" and record["precision"] == 64
    assert record["at_zero"] == record["at_one"] == []
    assert record["at_half"] == list(range(8))
    half = Fraction(1, 2)
    for side, regions, start, stop in (("left", left, 0, half), ("right", right, half, 1)):
        part = record[side]
        assert part["status"] == "complete" and part["regions"] == regions
        for before, cut, after in zip(regions[:-1], part["switches"], regions[1:], strict=True):
            assert cut["at_crossing"] == sorted(before + after)
            lower, upper = (Fraction(*cut[k]) for k in ("lower", "upper"))
            assert start < lower < upper < stop and upper - lower <= Fraction(1, 2**64)
            for p, labels in ((lower, before), (upper, after)):
                a, d = p.as_integer_ratio()
                masses = [sum(count*a**w*(d-a)**(29-w) for w, count in enumerate(row))
                          for row in spectrum["spectra"]]
                assert [i for i, v in enumerate(masses) if v == max(masses)] == labels
            start = upper

    path.write_text(json.dumps(syndrome))
    total = record["work"] + record["spectrum_work"]
    assert record == _run(capsys, *args, "--max-work", total, "--max-pairs", pairs)
    for flag, limit in (("--max-work", total), ("--max-pairs", pairs)):
        short = _run(capsys, *args, flag, limit - 1, code=2)
        assert short["status"] == "budget_exhausted" and "left" not in short


def test_low_precision_leaves_overlapping_brackets_unresolved(capsys, tmp_path):
    path = tmp_path / "sx.json"
    path.write_bytes(b"[1,3,7,9]")
    record = _run(capsys, path, "--length", 3, "--precision", 1)
    assert record["status"] == record["left"]["status"] == "unresolved"
    assert record["left"]["reason"] == "overlapping_root_brackets"
    assert record["left"]["regions"] == record["left"]["switches"] == []
    assert record["right"]["status"] == "complete" and record["right"]["regions"] == [[7]]


def test_constant_halves_and_per_stage_payload(capsys, tmp_path):
    path = tmp_path / "sx.json"
    path.write_bytes(b"[]")
    args = (path, "--max-pairs", 0, "--precision", 256)
    record = _run(capsys, *args, m=2)
    assert record["length"] == 2 and record["n"] == 7
    assert record["at_zero"] == record["at_one"] == [0]
    assert record["left"]["regions"] == record["right"]["regions"] == [[0]]
    assert record["payload_bits"] > simplex_spectra(2, [])["payload_bits"]
    cap = record["payload_bits"]
    assert record == _run(capsys, *args, "--max-bits", cap, "--max-input-bytes", 2, m=2)
    for flag, limit in (("--max-bits", cap - 1), ("--max-input-bytes", 1)):
        short = _run(capsys, *args, flag, limit, m=2, code=2)
        assert short["status"] == "budget_exhausted" and "right" not in short


def test_limits_precede_input_read(capsys, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("read an unadmitted syndrome")

    monkeypatch.setattr(simplex_gap, "load_json", forbidden)
    for flag in ("--max-sites", "--max-states", "--max-work", "--max-bits", "--max-degree"):
        assert _run(capsys, "unused", flag, 0, code=2)["status"] == "budget_exhausted"
    for flag, values in (("--precision", (0, 257, "true", 1.0)), ("--max-pairs", (-1, 2**63, "false", 1.5))):
        for value in values:
            assert _run(capsys, "unused", flag, value, code=2)["status"] == "invalid_request"


def test_strict_syndrome_input(capsys, tmp_path):
    path = tmp_path / "sx.json"
    for raw in ('{"sx":[],"extra":0}', '{"sx":[],"sx":[0]}', '{"sx":null}', "[true]",
                "[1.0]", "[NaN]", "[1,0]", "[0,0]", "[2]"):
        path.write_text(raw)
        assert _run(capsys, path, m=2, code=2)["status"] == "invalid_request"
