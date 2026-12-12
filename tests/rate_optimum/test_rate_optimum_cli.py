import json

from qeclang.cli import main


NO_MATRICES = ("--max-axis", 0, "--max-matrix-bits", 0)


def invoke(capsys, *args, code=0, command="cyclic-rate"):
    assert main([command, *map(str, args)]) == code
    return json.loads(capsys.readouterr().out)


def save(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


def inputs(tmp_path, capsys, *, order, weight, min_k, target):
    spec = save(tmp_path / "rate.json", dict(schema="qeclang.cyclic_rate_spec.v1", order=order,
                weight_a=weight, weight_b=weight, min_k=min_k))
    screen = invoke(capsys, "screen", spec, "--target", target)
    census = save(tmp_path / "census.json", screen["census"])
    domains = {}
    for i, row in enumerate(screen["census"]["domains"]):
        domain = invoke(capsys, "domain", spec, census, i)
        domains[row["divisor"]] = save(tmp_path / f"domain-{i}.json", domain)
    return spec, save(tmp_path / "screen.json", screen), domains


def coverage(tmp_path, capsys, domain):
    row = invoke(capsys, "evaluate-cover", domain, *NO_MATRICES, command="cyclic-domain")
    return save(tmp_path / "coverage.json", row)


def test_mix_coverage_and_bare_optimum_without_search(tmp_path, capsys, monkeypatch):
    from qeclang.experiments import cyclic_portfolio, domain_coverage, domain_optimum, rate_screen

    spec, screen, domains = inputs(tmp_path, capsys, order=6, weight=2, min_k=4, target=3)
    cover = coverage(tmp_path, capsys, domains["0x5"])
    proof = invoke(capsys, "optimize", domains["0x9"], "--index", 0, "--format", "proof",
                   *NO_MATRICES, command="cyclic-domain")
    member = save(tmp_path / "member.json", proof)

    def forbid(*args, **kwargs):
        raise AssertionError("combining existing proofs must not run a producer")

    monkeypatch.setattr(cyclic_portfolio, "certify_cyclic_portfolio", forbid)
    monkeypatch.setattr(domain_coverage, "evaluate_domain_coverage", forbid)
    monkeypatch.setattr(domain_optimum, "optimize_cyclic_domain", forbid)
    monkeypatch.setattr(rate_screen, "screen_cyclic_rate", forbid)
    row = invoke(capsys, "combine", spec, screen, member, cover, *NO_MATRICES)
    assert row["status"] == "optimal" and row["maximum"] == 2 and row["verdict"] == "ruled_out"
    path = save(tmp_path / "proof.json", row)
    read = ("inspect-optimum", spec, path, *NO_MATRICES)
    review = invoke(capsys, *read, "--target", 3)
    assert review["status"] == "checked" and review["result_status"] == "optimal"
    assert review["lower_bound"] == review["upper_bound"] == 2
    assert invoke(capsys, *read, "--target", 2, code=2)["status"] == "invalid_record"
    row["maximum"] = 3
    save(path, row)
    assert invoke(capsys, *read, code=2)["status"] == "invalid_record"


def test_transferred_nonrepresentative_evidence_and_duplicate_group(tmp_path, capsys):
    spec, screen, domains = inputs(tmp_path, capsys, order=7, weight=3, min_k=6, target=3)
    group, = json.loads(screen.read_text(encoding="utf-8"))["groups"]
    assert group["representative"]["divisor"] == "0xb"
    cover = coverage(tmp_path, capsys, domains["0xd"])
    before = invoke(capsys, "combine", spec, screen, code=2)
    assert before["status"] == "bounded" and (before["lower_bound"], before["upper_bound"]) == (2, 4)
    row = invoke(capsys, "combine", spec, screen, cover)
    assert row["best_group"] == 0 and row["maximum"] == 2
    assert invoke(capsys, "combine", spec, screen, cover, cover, code=2)["status"] == "invalid_record"
    proof = save(tmp_path / "proof.json", row)
    assert invoke(capsys, "inspect-optimum", spec, proof)["maximum"] == 2
    for flag in ("--max-census-steps", "--max-evaluations", "--max-members", "--max-groups",
                 "--max-affine-steps", "--max-rank-steps", "--max-exclusion-verify-steps"):
        verdict = invoke(capsys, "inspect-optimum", spec, proof, flag, 0, code=2)
        assert verdict["status"] == "budget_exhausted", flag


def test_combined_file_limits_and_strict_input(tmp_path, capsys):
    spec, screen, domains = inputs(tmp_path, capsys, order=5, weight=2, min_k=2, target=3)
    cover = coverage(tmp_path, capsys, domains["0x3"])
    # Input whitespace is discarded when the self-contained proof is assembled.
    with cover.open("ab") as stream:
        stream.write(b" " * 65536)
    sizes = [path.stat().st_size for path in (spec, screen, cover)]
    command = ("combine", spec, screen, cover)
    result = invoke(capsys, *command, "--max-input-bytes", max(sizes), "--max-total-input-bytes", sum(sizes))
    assert result["verdict"] == "attained" and result["maximum"] == 3
    for flag, cap in (("--max-input-bytes", max(sizes) - 1), ("--max-total-input-bytes", sum(sizes) - 1)):
        assert invoke(capsys, *command, flag, cap, code=2)["status"] == "budget_exhausted"
    assert invoke(capsys, *command, "--max-total-input-bytes", -1, code=2)["status"] == "invalid_request"
    assert invoke(capsys, *command, "--max-total-input-bytes", 0, code=2)["status"] == "budget_exhausted"
    missing = tmp_path / "missing.json"
    refused = invoke(capsys, "combine", spec, screen, missing, "--max-evidence", 0, code=2)
    assert refused["status"] == "budget_exhausted"
    cover.write_text('{"status":1,"status":2}', encoding="utf-8")
    assert invoke(capsys, *command, code=2)["status"] == "invalid_request"
    save(cover, None)
    assert invoke(capsys, *command, code=2)["status"] == "invalid_record"


def test_empty_population_needs_no_member_evidence(tmp_path, capsys):
    spec, screen, domains = inputs(tmp_path, capsys, order=5, weight=2, min_k=3, target=2)
    assert not domains
    row = invoke(capsys, "combine", spec, screen)
    assert row["status"] == row["verdict"] == "empty" and row["maximum"] is None
    proof = save(tmp_path / "empty.json", row)
    assert invoke(capsys, "inspect-optimum", spec, proof)["result_status"] == "empty"
    assert invoke(capsys, "inspect-optimum", spec, proof, "--target", 0, code=2)["status"] == "invalid_request"
    assert invoke(capsys, "inspect-optimum", spec, save(proof, {}), code=2)["status"] == "invalid_record"
