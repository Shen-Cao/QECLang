import json
from pathlib import Path

from qeclang.cli import main


ORDER_24 = Path(__file__).parents[2] / "examples" / "rates" / "order_24.json"


def invoke(capsys, *args, code=0, command="cyclic-rate"):
    assert main([command, *map(str, args)]) == code
    return json.loads(capsys.readouterr().out)


def save(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


def rate(tmp_path, min_k=6):
    return save(tmp_path / "order7.json", dict(schema="qeclang.cyclic_rate_spec.v1", order=7,
                weight_a=3, weight_b=3, min_k=min_k))


def test_rate_screen_reuses_checked_census_and_accounts_for_domain_overlap(tmp_path, capsys):
    census = save(tmp_path / "census.json", invoke(capsys, "census", ORDER_24))
    for target, verdict, remaining in ((9, "unresolved", 190176), (13, "ruled_out", 0)):
        result = invoke(capsys, "screen", ORDER_24, "--target", target, "--census", census)
        assert result["status"] == "screened" and result["verdict"] == verdict
        assert result["census_origin"] == "imported"
        assert result["positive_anchored_pairs"] == 372505
        assert result["remaining_anchored_pairs"] == remaining and result["remaining_pairs"] == 36 * remaining
        path = save(tmp_path / "screen.json", result)
        check = ("inspect-screen", ORDER_24, path)
        fresh = invoke(capsys, *check, "--target", target)
        assert fresh["status"] == "checked" and fresh["verdict"] == verdict
        assert fresh["remaining_anchored_pairs"] == remaining
        assert invoke(capsys, *check, "--target", target + 1, code=2)["status"] == "invalid_record"


def test_representative_is_a_group_position_and_supports_both_anchor_modes(tmp_path, capsys):
    spec = rate(tmp_path)
    report = invoke(capsys, "screen", spec, "--target", 5)
    assert len(report["groups"]) == 1 and len(report["groups"][0]["maps"]) == 2
    path = save(tmp_path / "screen.json", report)
    assert invoke(capsys, "inspect-screen", spec, path)["status"] == "checked"
    for flags, size in (((), 9), (("--unanchored",), 49)):
        raw = invoke(capsys, "representative", spec, path, 0, *flags)
        assert raw["anchored"] is (not flags)
        assert raw["divisor"] == report["groups"][0]["representative"]["divisor"]
        exported = save(tmp_path / "representative.json", raw)
        assert invoke(capsys, "count", exported, command="cyclic-domain")["size"] == size
    for index in (-1, 1, "true"):
        assert invoke(capsys, "representative", spec, path, index, code=2)["status"] == "invalid_request"
    report["groups"][0]["maps"][1][1] = 0
    save(path, report)
    assert invoke(capsys, "representative", spec, path, 0, code=2)["status"] == "invalid_record"


def test_census_and_screen_refusals_never_start_a_replacement_search(tmp_path, capsys):
    spec = rate(tmp_path)
    census = invoke(capsys, "census", spec)
    path = save(tmp_path / "prior.json", None)
    produce = ("screen", spec, "--target", 5, "--census", path)
    assert invoke(capsys, *produce, code=2)["status"] == "invalid_request"
    census["eligible_anchored_pairs"] += 1
    save(path, census)
    assert invoke(capsys, *produce, code=2)["status"] == "invalid_record"
    assert invoke(capsys, "screen", spec, "--target", 0, code=2)["status"] == "invalid_request"
    result = invoke(capsys, "screen", spec, "--target", 5, "--max-bound-candidates", 0)
    save(path, result)
    for cap in ("--max-input-bytes", "--max-steps", "--max-action-steps", "--max-class-steps",
                "--max-bound-steps"):
        review = invoke(capsys, "inspect-screen", spec, path, cap, 0, code=2)
        assert review["status"] == "budget_exhausted", cap
    result["remaining_pairs"] += 1
    save(path, result)
    assert invoke(capsys, "inspect-screen", spec, path, code=2)["status"] == "invalid_record"


def test_empty_rate_screen_is_verified_without_exporting_a_member(tmp_path, capsys):
    spec = rate(tmp_path, min_k=7)
    report = invoke(capsys, "screen", spec, "--target", 2)
    assert report["verdict"] == "empty" and report["groups"] == []
    path = save(tmp_path / "empty.json", report)
    assert invoke(capsys, "inspect-screen", spec, path)["verdict"] == "empty"
    assert invoke(capsys, "representative", spec, path, 0, code=2)["status"] == "invalid_request"


def test_denied_bound_production_retains_only_physical_width(tmp_path, capsys):
    spec = rate(tmp_path)
    row = invoke(capsys, "screen", spec, "--target", 5, "--max-bound-steps", 0)
    assert row["groups"][0]["bound"] is None and row["upper_bound"] == 14
    assert row["verdict"] == "unresolved" and row["remaining_anchored_pairs"] == 18
    path = save(tmp_path / "width.json", row)
    verified = invoke(capsys, "inspect-screen", spec, path, "--max-bound-steps", 0)
    assert verified["status"] == "checked" and verified["remaining_pairs"] == 98
