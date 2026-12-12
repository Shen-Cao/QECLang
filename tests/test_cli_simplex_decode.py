import json

import pytest

from qeclang.cli import main
from qeclang.commands import simplex_gap


def invoke(capsys, *args, code=0):
    assert main(["simplex-gap", *map(str, args)]) == code
    output = capsys.readouterr().out
    row = json.loads(output)
    assert output == json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n"
    return row


def test_seed_minimizers_and_exact_budget(capsys, tmp_path):
    path = tmp_path / "seed.json"
    path.write_bytes(b"[0,1,2,3]")
    result = invoke(capsys, "seed", "--m", 3, path, "--max-sites", 7, "--max-states", 8,
                    "--max-work", 54, "--max-input-bytes", 9)
    assert result["status"] == "exact"
    assert result["schema"] == "qeclang.simplex_seed_decode.v1"
    assert result["costs"] == [3]*7 + [7]
    assert result["minimizing_labels"] == list(range(7))
    assert result["minimum_weight"] == 3
    assert result["correction"] == [2, 4, 5]
    assert result["multiplicity"] == 7


def test_decode_accepts_list_or_exact_object(capsys, tmp_path):
    path = tmp_path / "sx.json"
    path.write_bytes(b"[0,4,8,12]")
    result = invoke(capsys, "decode", "--m", 3, path)
    assert result["status"] == "exact"
    assert result["schema"] == "qeclang.simplex_product_decode.v1"
    assert (result["length"], result["n"], result["minimum_weight"]) == (4, 40, 3)
    assert result["correction"] == [8, 16, 20]
    assert result["multiplicity"] == result["logical_classes"] == 7
    path.write_bytes(b'{"sx":[0,4,8,12]}')
    assert result == invoke(capsys, "decode", "--m", 3, "--max-sites", 40, path)


def test_multislice_bounds_are_success_and_work_is_cumulative(capsys, tmp_path):
    path = tmp_path / "sx.json"
    path.write_bytes(b'{"sx":[0,2]}')
    args = ("decode", "--m", 2, "--length", 3, path, "--max-sites", 11, "--max-states", 4)
    row = invoke(capsys, *args, "--max-work", 66)
    assert row["status"] == "bounded"
    assert (row["lower_bound"], row["upper_bound"]) == (1, 2)
    assert row["minimum_weight"] is row["logical_classes"] is row["multiplicity"] is None
    assert row["walsh_work"] == 66 and row["transforms"] == 3
    short = invoke(capsys, *args, "--max-work", 65, code=2)
    assert short["status"] == "budget_exhausted"
    assert "max_work" in short["reason"]


@pytest.mark.parametrize("verb,cap", [("seed", 6), ("decode", 39)])
def test_preflight_before_read(capsys, monkeypatch, verb, cap):
    def forbidden(*args, **kwargs):
        raise AssertionError("unexpected input read")

    monkeypatch.setattr(simplex_gap, "load_json", forbidden)
    for options in (("--max-sites", cap), ("--max-states", 7), ("--max-work", 53)):
        row = invoke(capsys, verb, "--m", 3, "unused", *options, code=2)
        assert row["status"] == "budget_exhausted"
    row = invoke(capsys, verb, "--m", 1 << 90, "unused", code=2)
    assert row["status"] == "budget_exhausted"
    for flag in ("--max-sites", "--max-states", "--max-work"):
        row = invoke(capsys, verb, "--m", 3, flag, -1, "unused", code=2)
        assert row["status"] == "invalid_request"


@pytest.mark.parametrize("verb", ["seed", "decode"])
def test_zero_syndrome_and_byte_limit(capsys, tmp_path, verb):
    path = tmp_path / "empty.json"
    path.write_bytes(b"[]")
    row = invoke(capsys, verb, "--m", 3, path, "--max-input-bytes", 2)
    assert row["minimum_weight"] == 0
    assert row["multiplicity"] == 1
    assert row["correction"] == []
    short = invoke(capsys, verb, "--m", 3, path, "--max-input-bytes", 1, code=2)
    assert short["status"] == "budget_exhausted"


@pytest.mark.parametrize("verb,raw", [
    ("seed", b'{"sx":[]}'), ("seed", b"[4]"), ("seed", b"[1,0]"), ("seed", b"[false]"),
    ("decode", b'{"sx":[0],"label":0}'), ("decode", b'{"sx":[],"sx":[0]}'),
    ("decode", b'{"sx":null}'), ("decode", b"[1,1]"), ("decode", b"[16]"),
    ("decode", b"[1.0]"), ("decode", b"[NaN]"), ("decode", b"[true]"),
])
def test_strict_syndrome_input(capsys, tmp_path, verb, raw):
    path = tmp_path / "invalid.json"
    path.write_bytes(raw)
    result = invoke(capsys, verb, "--m", 3, path, code=2)
    assert result["status"] == "invalid_request"
