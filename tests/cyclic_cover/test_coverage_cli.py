import json

from qeclang.cli import main


NO_MATRICES = ("--max-axis", 0, "--max-matrix-bits", 0)


def invoke(capsys, *args, code=0):
    assert main(["cyclic-domain", *map(str, args)]) == code
    return json.loads(capsys.readouterr().out)


def save(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


def domain(tmp_path, **options):
    record = dict(schema="qeclang.cyclic_divisor_spec.v1", order=5, divisor="0x3",
                  weight_a=2, weight_b=2, anchored=True)
    return save(tmp_path / "domain.json", {**record, **options})


def test_verified_cover_to_weighted_histogram_without_matrices(tmp_path, capsys):
    spec = domain(tmp_path)
    cover = invoke(capsys, "cover", spec)
    assert cover["status"] == "complete" and len(cover["groups"]) == 2
    assert sorted(row[0] for group in cover["groups"] for row in group["maps"]) == list(range(16))
    saved = save(tmp_path / "cover.json", cover)
    review = invoke(capsys, "inspect-cover", spec, saved)
    assert review["status"] == "checked" and review["group_count"] == 2
    report = invoke(capsys, "evaluate-cover", spec, "--cover", saved, "--max-steps", 1000,
                    "--max-total-steps", 1500, "--region-seed", 17, *NO_MATRICES)
    assert report["status"] == "optimal" and report["maximum"] == 3
    assert report["size"] == report["covered"] == report["exact_members"] == 16
    assert report["evaluated_groups"] == 2 and report["histogram"] == {"2": 8, "3": 8}
    assert 0 < report["production_steps"] <= 1500
    result = save(tmp_path / "result.json", report)
    check = ("inspect-coverage", spec, result, *NO_MATRICES)
    verified = invoke(capsys, *check)
    assert verified["result_status"] == "optimal" and verified["maximum"] == 3
    assert invoke(capsys, *check, "--max-evaluations", 1, code=2)["status"] == "budget_exhausted"
    report["histogram"] = {"2": 7, "3": 9}
    save(result, report)
    assert invoke(capsys, *check, code=2)["status"] == "invalid_record"


def test_incomplete_mapping_and_incomplete_assessment_are_distinct(tmp_path, capsys):
    spec = domain(tmp_path)
    prefix = invoke(capsys, "cover", spec, "--max-members", 1, code=2)
    assert prefix["status"] == "partial" and prefix["covered"] == 1 and not prefix["complete"]
    saved = save(tmp_path / "prefix.json", prefix)
    assert invoke(capsys, "inspect-cover", spec, saved)["status"] == "checked"
    partial = invoke(capsys, "evaluate-cover", spec, "--cover", saved, code=2)
    assert partial["covered"] == partial["exact_members"] == 1 and not partial["complete"]
    assert partial["unassessed_members"] == 15 and partial["maximum"] is None
    limited = invoke(capsys, "evaluate-cover", spec, "--max-evaluations", 1, code=2)
    assert limited["complete"] and limited["evaluated_groups"] == 1
    assert limited["exact_members"] == limited["unassessed_members"] == 8
    assert limited["upper_bound"] == 5
    fallback = invoke(capsys, "evaluate-cover", spec, "--max-evaluations", 1, "--max-bound-steps", 0, code=2)
    assert fallback["upper_bound"] == 10 and fallback["bound"] is None
    stopped = invoke(capsys, "evaluate-cover", spec, "--max-total-steps", 0, code=2)
    assert stopped["status"] == "incomplete" and stopped["unassessed_members"] == 16
    for result in (partial, limited, fallback, stopped):
        receipt = save(tmp_path / "limited.json", result)
        checked = invoke(capsys, "inspect-coverage", spec, receipt)
        assert checked["status"] == "checked" and checked["maximum"] is None


def test_zero_dimension_and_empty_domains(tmp_path, capsys):
    for options, size, status in ((dict(weight_a=3), 0, "empty"),
                                  (dict(divisor="0x1", weight_a=1), 4, "no_logicals")):
        spec = domain(tmp_path, **options)
        result = invoke(capsys, "evaluate-cover", spec)
        assert result["size"] == result["zero_members"] == size
        assert result["status"] == status and result["maximum"] is None
        path = save(tmp_path / "empty.json", result)
        assert invoke(capsys, "inspect-coverage", spec, path)["result_status"] == status


def test_refuse_invalid_maps_and_recheck_using_reader_budgets(tmp_path, capsys):
    spec = domain(tmp_path)
    cover = invoke(capsys, "cover", spec)
    path = save(tmp_path / "cover.json", cover)
    for cap in ("--max-input-bytes", "--max-affine-steps", "--max-rank-steps", "--max-groups",
                "--max-half-tuples", "--max-domain-steps", "--max-order", "--max-terms"):
        refused = invoke(capsys, "inspect-cover", spec, path, cap, 0, code=2)
        assert refused["status"] == "budget_exhausted", cap
    cover["groups"][0]["maps"][0][1] = 0
    save(path, cover)
    assert invoke(capsys, "inspect-cover", spec, path, code=2)["status"] == "invalid_record"
    assert invoke(capsys, "evaluate-cover", spec, "--cover", path, code=2)["status"] == "invalid_record"
    save(path, None)
    assert invoke(capsys, "evaluate-cover", spec, "--cover", path, code=2)["status"] == "invalid_request"
    assert invoke(capsys, "cover", spec, "--max-members", -1, code=2)["status"] == "invalid_request"


def test_nonbinomial_receipt_obeys_new_quotient_reader_limits(tmp_path, capsys):
    spec = domain(tmp_path, order=7, divisor="0xb", weight_a=3, weight_b=3)
    result = invoke(capsys, "evaluate-cover", spec, *NO_MATRICES)
    assert result["maximum"] == 2 and result["histogram"] == {"2": 9}
    path = save(tmp_path / "nonbinomial.json", result)
    refused = invoke(capsys, "inspect-coverage", spec, path, "--max-cyclic-algebra-steps", 0, code=2)
    assert refused["status"] == "budget_exhausted"
