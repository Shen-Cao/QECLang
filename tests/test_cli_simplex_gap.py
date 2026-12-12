import json

import pytest

from qeclang.cli import main


def invoke(capsys, *args, code=0):
    assert main(["simplex-gap", *map(str, args)]) == code
    return json.loads(capsys.readouterr().out)


def test_symbolic_profile_and_integer_cap(capsys):
    result = invoke(capsys, "profile", "--m", 4)
    assert result["schema"] == "qeclang.simplex_gap.v1"
    assert (result["n"], result["k"], result["distance"]) == (197, 4, 8)
    assert result["minimum_weight"] == 7
    assert result["price_ratio"] == result["all_check_lp"] == [5, 1]
    assert result["additive_gap"] == [2, 1]
    assert invoke(capsys, "profile", "--m", 512)["distance"] == 1 << 511
    short = invoke(capsys, "profile", "--m", 512, "--max-integer-bits", 512, code=2)
    assert short["status"] == "budget_exhausted"


def test_word_and_raw_support_classification(capsys, tmp_path):
    path = tmp_path / "word.json"
    options = ("--m", 3, "--length", 5, "--max-sites", 51)
    word = invoke(capsys, "word", *options)
    assert word == {"label": 1, "sx": [0, 5, 10, 15], "z": [5, 15, 25]}
    for data in (word, word["z"], {"z": word["z"], "label": 1}):
        path.write_text(json.dumps(data), encoding="utf-8")
        result = invoke(capsys, "classify", *options, path)
        assert result == {"weight": 3, "label": 1, "class_minimum": 3,
                          "minimum_in_class": True, "global_minimum": True}
    origin = invoke(capsys, "word", *options, "--label", 0)
    path.write_text(json.dumps(origin), encoding="utf-8")
    result = invoke(capsys, "classify", *options, path)
    assert result["class_minimum"] == 7
    assert result["minimum_in_class"] and not result["global_minimum"]


@pytest.mark.parametrize("change", [
    {"sx": [False, 5, 10, 15]}, {"sx": [0, 5, 10, 16]}, {"label": True},
    {"label": 2}, {"z": [5, 15]}, {"z": [5, 15, 15, 15, 25]}, {"extra": 1},
])
def test_untrusted_word_fields(capsys, tmp_path, change):
    word = {"z": [5, 15, 25], "sx": [0, 5, 10, 15], "label": 1}
    path = tmp_path / "word.json"
    path.write_text(json.dumps(word | change), encoding="utf-8")
    result = invoke(capsys, "classify", "--m", 3, "--length", 5, path, code=2)
    assert result["status"] == "invalid_request"


def test_mixture_uses_original_row_indices_and_checks_file_cap(capsys, tmp_path):
    path = tmp_path / "rows.json"
    path.write_bytes(b"[0,4]")
    result = invoke(capsys, "mix", "--m", 3, path, "--max-input-bytes", 5)
    assert result == {"slice_labels": [1, 3, 4, 6], "size": 4, "rhs": 0,
                      "ones_mass": [1, 3], "uniform_weight": 0, "uniform_mass": [2, 3]}
    result = invoke(capsys, "mix", "--m", 3, "--length", 5, path)
    assert (result["size"], result["rhs"], result["uniform_mass"]) == (3, 1, [1, 1])
    for verb in ("classify", "mix"):
        short = invoke(capsys, verb, "--m", 3, path, "--max-input-bytes", 4, code=2)
        assert short["status"] == "budget_exhausted"


@pytest.mark.parametrize("verb,raw", [
    ("mix", b"[16]"), ("mix", b"[1,0]"), ("mix", b"[true]"), ("mix", b"[0,0]"),
    ("classify", b'{"z":[],"z":[4,12,20]}'), ("classify", b"[NaN]"),
])
def test_strict_inputs(capsys, tmp_path, verb, raw):
    path = tmp_path / "support.json"
    path.write_bytes(raw)
    assert invoke(capsys, verb, "--m", 3, path, code=2)["status"] == "invalid_request"


def test_request_errors_and_site_caps(capsys):
    for args in (("profile", "--m", 1), ("profile", "--m", 4, "--max-integer-bits", 0),
                 ("word", "--m", 3, "--length", 1), ("word", "--m", 3, "--label", 8),
                 ("word", "--m", "true")):
        assert invoke(capsys, *args, code=2)["status"] == "invalid_request"
    short = invoke(capsys, "word", "--m", 3, "--length", 5, "--max-sites", 50, code=2)
    assert short["status"] == "budget_exhausted"
    assert invoke(capsys, "word", "--m", 1 << 90, code=2)["status"] == "budget_exhausted"
