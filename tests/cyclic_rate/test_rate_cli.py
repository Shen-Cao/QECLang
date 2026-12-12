import json
from math import comb
from pathlib import Path

from qeclang.cli import main


def invoke(capsys, *args, code=0, command="cyclic-rate"):
    assert main([command, *map(str, args)]) == code
    return json.loads(capsys.readouterr().out)


def save(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


def rate(tmp_path, **options):
    spec = dict(schema="qeclang.cyclic_rate_spec.v1", order=5, weight_a=2, weight_b=2, min_k=2)
    return save(tmp_path / "rate.json", {**spec, **options})


def test_verified_domain_exports_in_both_anchor_conventions(tmp_path, capsys):
    spec = rate(tmp_path)
    result = invoke(capsys, "census", spec)
    assert result["status"] == "certified"
    assert result["total_pairs"] == result["eligible_pairs"] == 100
    assert result["anchored_pairs"] == result["eligible_anchored_pairs"] == 16
    path = save(tmp_path / "receipt.json", result)
    checked = invoke(capsys, "inspect", spec, path)
    assert checked["status"] == "checked"
    assert checked["domains"] == [{"divisor": "0x3", "anchored": 16, "total": 100}]
    for mode, count in (((), 16), (("--unanchored",), 100)):
        domain = invoke(capsys, "domain", spec, path, 0, *mode)
        assert domain["anchored"] is (not mode)
        exported = save(tmp_path / "domain.json", domain)
        assert invoke(capsys, "count", exported, command="cyclic-domain")["size"] == count


def test_a3_domain_overlaps_are_counted_once(tmp_path, capsys):
    spec = rate(tmp_path, order=24, weight_a=4, weight_b=4, min_k=6)
    census = invoke(capsys, "census", spec)
    path = save(tmp_path / "census.json", census)
    checked = invoke(capsys, "inspect", spec, path)
    assert checked["total_pairs"] == comb(24, 4)**2 and checked["anchored_pairs"] == comb(23, 3)**2
    # The 0x9 and 0xf domains intersect in the multiples of 0x2d.
    assert checked["eligible_anchored_pairs"] == 427**2 + 451**2 - 115**2
    assert checked["eligible_pairs"] == 36 * checked["eligible_anchored_pairs"]
    index = next(i for i, row in enumerate(checked["domains"]) if row["divisor"] == "0x9")
    example = Path(__file__).parents[2] / "examples" / "domains" / "a3_divisor.json"
    assert invoke(capsys, "domain", spec, path, index) == json.loads(example.read_text(encoding="utf-8"))


def test_empty_seed_has_one_support_in_either_count(tmp_path, capsys):
    spec = rate(tmp_path, weight_a=0)
    result = invoke(capsys, "census", spec)
    assert result["total_pairs"] == result["eligible_pairs"] == 10
    assert result["anchored_pairs"] == result["eligible_anchored_pairs"] == 4


def test_export_rejects_tampering_and_indices_outside_verified_list(tmp_path, capsys):
    spec = rate(tmp_path)
    census = invoke(capsys, "census", spec)
    path = save(tmp_path / "receipt.json", census)
    for index in (-1, 1, "true", "0.5"):
        assert invoke(capsys, "domain", spec, path, index, code=2)["status"] == "invalid_request"
    census["domains"][0]["divisor"] = "0x1"
    save(path, census)
    for verb in (("inspect", spec, path), ("domain", spec, path, 0)):
        assert invoke(capsys, *verb, code=2)["status"] == "invalid_record"
    other = rate(tmp_path, min_k=3)
    none = invoke(capsys, "census", other)
    assert none["eligible_pairs"] == 0 and none["domains"] == []
    assert invoke(capsys, "domain", other, save(path, none), 0, code=2)["status"] == "invalid_request"


def test_producer_and_reader_guards_and_strict_json(tmp_path, capsys):
    spec = rate(tmp_path, order=7, weight_a=3, weight_b=3, min_k=5)
    path = save(tmp_path / "receipt.json", invoke(capsys, "census", spec))
    for flag in ("--max-order", "--max-terms", "--max-supports", "--max-groups", "--max-products",
                 "--max-bits", "--max-steps", "--max-input-bytes"):
        assert invoke(capsys, "census", spec, flag, 0, code=2)["status"] == "budget_exhausted", flag
    for flag in ("--max-steps", "--max-bits", "--max-supports"):
        assert invoke(capsys, "domain", spec, path, 0, flag, 0, code=2)["status"] == "budget_exhausted"
    refused = invoke(capsys, "inspect", spec, path, "--max-input-bytes", spec.stat().st_size, code=2)
    assert refused["status"] == "budget_exhausted"
    path.write_text('{"n":1,"n":2}', encoding="utf-8")
    assert invoke(capsys, "inspect", spec, path, code=2)["status"] == "invalid_request"
    assert invoke(capsys, "census", rate(tmp_path, weight_b=True), code=2)["status"] == "invalid_request"
