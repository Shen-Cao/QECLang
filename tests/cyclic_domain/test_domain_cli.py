import json
from math import comb
from pathlib import Path
from random import Random

from qeclang.cli import main


def invoke(capsys, *args, code=0):
    assert main(["cyclic-domain", *map(str, args)]) == code
    return json.loads(capsys.readouterr().out)


def save(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


def specification(tmp_path, **options):
    data = dict(schema="qeclang.cyclic_divisor_spec.v1", order=7, divisor="0xb",
                weight_a=3, weight_b=3, anchored=True)
    return save(tmp_path / "domain.json", {**data, **options})


def test_nonreciprocal_divisor_index_roundtrip_and_independent_inspection(tmp_path, capsys):
    spec = specification(tmp_path)
    summary = invoke(capsys, "count", spec)
    assert summary["status"] == "counted" and summary["dimension_floor"] == 6
    assert (summary["count_a"], summary["count_b"], summary["size"]) == (3, 3, 9)
    for index in (0, 8):
        row = invoke(capsys, "select", spec, index)
        assert row["status"] == "certified" and row["k"] >= 6 and row["index"] == index
        source = save(tmp_path / "lift.json", row["construction"])
        assert invoke(capsys, "rank", spec, source)["index"] == index
        assert invoke(capsys, "rank", spec, source, "--format", "construction") == row["construction"]
        path = save(tmp_path / "choice.json", row)
        assert invoke(capsys, "check", spec, path)["status"] == "checked"
        row["index"] = 4
        changed = invoke(capsys, "check", spec, save(path, row), code=2)
        assert changed["status"] == "invalid_record"


def test_seeded_uniform_index_and_explicit_anchor_policy(tmp_path, capsys):
    for anchored in (True, False):
        spec = specification(tmp_path, divisor="0x3", weight_a=2, weight_b=4, anchored=anchored)
        counts = invoke(capsys, "count", spec)
        expected = comb(7 - anchored, 2 - anchored) * comb(7 - anchored, 4 - anchored)
        assert counts["size"] == expected
        index = Random(104729).randrange(expected)
        selection = invoke(capsys, "select", spec, index)
        sampled = invoke(capsys, "sample", spec, "--seed", 104729)
        assert sampled == selection
        for args in (("sample", spec, "--seed", 104729), ("select", spec, index)):
            assert invoke(capsys, *args, "--format", "construction") == sampled["construction"]


def test_native_a2_ranks_the_reversed_first_syndrome_support(tmp_path, capsys):
    source = Path(__file__).parents[2] / "examples" / "constructions" / "generalized_bicycle_a2.json"
    spec = specification(tmp_path, order=63, divisor="0x7c39", weight_a=5, weight_b=5)
    row = invoke(capsys, "rank", spec, source)
    assert (row["size"], row["index"], row["k"]) == (900, 34, 28)
    actual = invoke(capsys, "select", spec, 34, "--format", "construction")
    assert actual == json.loads(source.read_text(encoding="utf-8"))
    actual["a"]["entries"] = [[[[0], [1], [14], [16], [22]]]]
    wrong = save(tmp_path / "reversed.json", actual)
    assert invoke(capsys, "rank", spec, wrong, code=2)["status"] == "invalid_request"


def test_no_choices_and_empty_seed_are_distinct(tmp_path, capsys):
    spec = specification(tmp_path, divisor="0x3")
    count = invoke(capsys, "count", spec)
    assert count["size"] == 0
    path = save(tmp_path / "count.json", count)
    checked = invoke(capsys, "check", spec, path)
    assert checked["status"] == "checked" and checked["size"] == 0
    count["size"] = 1
    assert invoke(capsys, "check", spec, save(path, count), code=2)["status"] == "invalid_record"
    assert invoke(capsys, "sample", spec, "--seed", 1, code=2)["status"] == "no_candidates"
    assert invoke(capsys, "select", spec, 0, code=2)["status"] == "invalid_request"
    free = specification(tmp_path, divisor="0x1", weight_a=0, weight_b=0)
    pair = invoke(capsys, "sample", free, "--seed", -1)
    assert (pair["size"], pair["index"], pair["k"]) == (1, 0, 14)


def test_rejected_requests_and_byte_limits(tmp_path, capsys):
    spec = specification(tmp_path)
    for index in (-1, 9, "true", "0.5"):
        assert invoke(capsys, "select", spec, index, code=2)["status"] == "invalid_request"
    choice = invoke(capsys, "select", spec, 0)
    for verb, contents in (("rank", choice["construction"]), ("check", choice)):
        path = save(tmp_path / "input.json", contents)
        small = invoke(capsys, verb, spec, path, "--max-input-bytes", spec.stat().st_size, code=2)
        assert small["status"] == "budget_exhausted"
    spec.write_text('{"order": 3, "order": 7}', encoding="utf-8")
    assert invoke(capsys, "count", spec, code=2)["status"] == "invalid_request"
    for bad in ({"anchored": 1}, {"divisor": "0x7"}, {"weight_b": -1}):
        assert invoke(capsys, "count", specification(tmp_path, **bad), code=2)["status"] == "invalid_request"


def test_count_and_chart_work_are_independently_bounded(tmp_path, capsys):
    spec = specification(tmp_path)
    for cap in ("--max-order", "--max-terms", "--max-half-tuples", "--max-steps", "--max-input-bytes"):
        assert invoke(capsys, "count", spec, cap, 0, code=2)["status"] == "budget_exhausted"
    assert invoke(capsys, "count", spec, "--max-chart-steps", 0)["size"] == 9
    refused = invoke(capsys, "select", spec, 0, "--format", "construction", "--max-chart-steps", 0, code=2)
    assert refused["status"] == "budget_exhausted"
    row = save(tmp_path / "choice.json", invoke(capsys, "select", spec, 0))
    for cap in ("--max-steps", "--max-chart-steps"):
        assert invoke(capsys, "check", spec, row, cap, 0, code=2)["status"] == "budget_exhausted"
