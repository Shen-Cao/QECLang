from fractions import Fraction
import json

import pytest

from qeclang.cli import main
from qeclang.commands import simplex_gap


def _run(capsys, verb, path, *options, m=2, code=0):
    args = ("simplex-gap", verb, "--m", m, path, *options)
    assert main(list(map(str, args))) == code
    wire = capsys.readouterr().out
    result = json.loads(wire)
    assert wire == json.dumps(result, sort_keys=True, separators=(",", ":")) + "\n"
    return result


def test_spectrum_reversal_and_exact_limits(capsys, tmp_path):
    path = tmp_path / "sx.json"
    path.write_bytes(b"[0,2,4,6]")
    record = _run(capsys, "spectrum", path, "--length", 3, m=3)
    assert record["schema"] == "qeclang.simplex_spectra.v1"
    assert record["n"] == 29 and record["syndrome"] == [0, 2, 4, 6]
    assert len(record["spectra"]) == 8
    assert all(len(row) == 30 and sum(row) == 2**14 for row in record["spectra"])
    assert record["spectra"][0][3:5] == [0, 7] and record["spectra"][5][3:5] == [1, 3]
    path.write_bytes(b'{"sx":[0,2,4,6]}')
    assert record == _run(capsys, "spectrum", path, "--length", 3, "--max-degree", 29,
                          "--max-sites", 29, "--max-states", record["states"],
                          "--max-work", record["work"], "--max-bits", record["payload_bits"], m=3)


def test_crossover_brackets_the_decision_and_charges_both_stages(capsys, tmp_path):
    path = tmp_path / "sx.json"
    path.write_bytes(b'{"sx":[0,2,4,6]}')
    args = (path, "--length", 3)
    spectrum = _run(capsys, "spectrum", *args, m=3)
    record = _run(capsys, "crossover", *args, m=3)
    assert record["schema"] == "qeclang.posterior_crossing.v1"
    assert all(record[k] == spectrum[k] for k in ("m", "length", "n", "syndrome"))
    assert record["status"] == "single_crossing"
    assert record["lower_labels"] == [5] and record["upper_labels"] == [0]
    assert record["at_zero"] == [] and record["at_half"] == list(range(8))
    assert record["crossing"]["at_crossing"] == [0, 5]
    assert record["spectrum_work"] == spectrum["work"]
    lower, upper = (Fraction(*record["crossing"][k]) for k in ("lower", "upper"))
    assert Fraction(1, 10) < lower < upper < Fraction(1, 4)
    assert upper - lower <= Fraction(1, 2**64)
    for p, label in ((lower, 5), (upper, 0)):
        a, d = p.as_integer_ratio()
        masses = [sum(value*a**w*(d-a)**(29-w) for w, value in enumerate(row))
                  for row in spectrum["spectra"]]
        assert [i for i, value in enumerate(masses) if value == max(masses)] == [label]
    total = record["work"] + record["spectrum_work"]
    path.write_bytes(b"[0,2,4,6]")
    assert record == _run(capsys, "crossover", *args, "--precision", 64, "--max-work", total, m=3)
    short = _run(capsys, "crossover", *args, "--max-work", total - 1, m=3, code=2)
    assert short["status"] == "budget_exhausted" and "crossing" not in short


def test_multiple_changes_remain_unresolved(capsys, tmp_path):
    path = tmp_path / "sx.json"
    path.write_bytes(b"[1,3,7,9]")
    args = (path, "--length", 3)
    for a, d, expected in ((1, 10, [3]), (1, 4, [4]), (4, 9, [1, 5])):
        exact = _run(capsys, "posterior", *args, "--numerator", a, "--denominator", d, m=3)
        assert exact["map_labels"] == expected
    record = _run(capsys, "crossover", *args, m=3)
    assert record["status"] == "unresolved" and record["crossing"] is None
    assert record["lower_labels"] is record["upper_labels"] is None


def test_crossover_enforces_analysis_payload_limit(capsys, tmp_path):
    path = tmp_path / "sx.json"
    path.write_bytes(b"[]")
    spectrum = _run(capsys, "spectrum", path)
    args = ("crossover", path, "--precision", 256)
    record = _run(capsys, *args)
    assert record["precision"] == 256 and record["payload_bits"] > spectrum["payload_bits"]
    assert record == _run(capsys, *args, "--max-bits", record["payload_bits"])
    short = _run(capsys, *args, "--max-bits", record["payload_bits"] - 1, code=2)
    assert short["status"] == "budget_exhausted" and "crossing" not in short


@pytest.mark.parametrize("verb", ["spectrum", "crossover"])
def test_default_length_and_file_budget(capsys, tmp_path, verb):
    path = tmp_path / "sx.json"
    path.write_bytes(b"[]")
    record = _run(capsys, verb, path, "--max-input-bytes", 2)
    assert record["length"] == 2 and record["n"] == 7
    if verb == "crossover":
        assert record["status"] == "constant" and record["crossing"] is None
        assert record["lower_labels"] == record["upper_labels"] == [0]
    short = _run(capsys, verb, path, "--max-input-bytes", 1, code=2)
    assert short["status"] == "budget_exhausted"


@pytest.mark.parametrize("verb", ["spectrum", "crossover"])
def test_limits_precede_input_read(capsys, monkeypatch, verb):
    def forbidden(*args, **kwargs):
        pytest.fail("read an unadmitted syndrome")

    monkeypatch.setattr(simplex_gap, "load_json", forbidden)
    for flag in ("--max-sites", "--max-states", "--max-work", "--max-bits", "--max-degree"):
        short = _run(capsys, verb, "unused", flag, 0, code=2)
        assert short["status"] == "budget_exhausted" and "spectra" not in short
    assert _run(capsys, verb, "unused", m=2**90, code=2)["status"] == "budget_exhausted"
    for flag, value in (("--max-work", -1), ("--max-bits", "true"), ("--max-degree", 4097)):
        assert _run(capsys, verb, "unused", flag, value, code=2)["status"] == "invalid_request"
    if verb == "crossover":
        for value in ("true", 1.0, 0, 257):
            bad = _run(capsys, verb, "unused", "--precision", value, code=2)
            assert bad["status"] == "invalid_request"


@pytest.mark.parametrize("verb", ["spectrum", "crossover"])
def test_strict_syndrome_input(capsys, tmp_path, verb):
    path = tmp_path / "sx.json"
    for raw in ('{"sx":[],"extra":0}', '{"sx":[],"sx":[0]}', '{"sx":null}', "[true]",
                "[1.0]", "[NaN]", "[1,0]", "[0,0]", "[2]"):
        path.write_text(raw)
        assert _run(capsys, verb, path, code=2)["status"] == "invalid_request"
