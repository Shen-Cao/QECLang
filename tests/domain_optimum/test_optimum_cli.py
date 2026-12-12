import json
from pathlib import Path

from qeclang.cli import main


DOMAINS = Path(__file__).parents[2] / "examples" / "domains"
A2 = DOMAINS / "a2_divisor.json"
A3 = DOMAINS / "a3_divisor.json"


def invoke(capsys, *args, code=0):
    assert main(["cyclic-domain", *map(str, args)]) == code
    return json.loads(capsys.readouterr().out)


def save(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def domain(tmp_path, order, weight):
    return save(tmp_path / "domain.json", dict(schema="qeclang.cyclic_divisor_spec.v1", order=order,
                divisor="0x3", weight_a=weight, weight_b=weight, anchored=True))


def test_exact_member_meets_domain_bound_and_reader_checks_only_the_proof(capsys, tmp_path):
    produce = ("optimize", A3, "--index", 29973)
    search = invoke(capsys, *produce)
    assert search["status"] == "optimal" and search["index"] == 29973
    assert search["maximum"] == search["member_distance"] == 8
    path = save(tmp_path / "search.json", search)
    inspected = invoke(capsys, "inspect-optimum", A3, path)
    assert inspected["status"] == "checked" and inspected["history_verified"] is False
    assert inspected["maximum"] == 8
    proof = invoke(capsys, *produce, "--format", "proof")
    bare = save(tmp_path / "proof.json", proof)
    assert invoke(capsys, "inspect-optimum", A3, bare)["maximum"] == 8
    assert invoke(capsys, "inspect-optimum", A2, bare, code=2)["status"] == "invalid_record"
    search["maximum"] = 9
    assert invoke(capsys, "inspect-optimum", A3, save(path, search), code=2)["status"] == "invalid_record"


def test_bounded_search_exports_a_valid_interval_without_claiming_optimality(capsys, tmp_path):
    produce = ("optimize", A2, "--index", 34, "--regions", 1, "--max-steps", 150_000)
    result = invoke(capsys, *produce, code=2)
    assert result["status"] == "bounded" and result["member_distance"] == 8
    assert (result["lower_bound"], result["upper_bound"], result["maximum"]) == (8, 22, None)
    parts = [save(tmp_path / f"{name}.json", result["proof"][name]) for name in ("choice", "bound", "portfolio")]
    combined = invoke(capsys, "combine", A2, *parts, code=2)
    assert combined["status"] == "bounded" and combined["maximum"] is None
    proof = save(tmp_path / "bounded.json", invoke(capsys, *produce, "--format", "proof"))
    read = ("inspect-optimum", A2, proof)
    checked = invoke(capsys, *read)
    assert checked["status"] == "checked" and checked["maximum"] is None
    for cap in ("--max-axis", "--max-input-bytes", "--max-cyclic-algebra-steps", "--max-bound-steps",
                "--max-domain-steps", "--max-chart-steps", "--max-exclusion-verify-steps"):
        assert invoke(capsys, *read, cap, 0, code=2)["status"] == "budget_exhausted", cap


def test_independent_sampling_controls_and_symbolic_inspection(capsys, tmp_path):
    source = domain(tmp_path, 13, 2)
    symbolic = ("--max-axis", 0, "--max-matrix-bits", 0)
    produce = ("optimize", source, "--seed", 17, "--max-trials", 3, "--max-total-steps", 100_000,
               "--max-bound-candidates", 0, *symbolic)
    result = invoke(capsys, *produce, "--region-seed", 31, code=2)
    other = invoke(capsys, *produce, "--region-seed", 37, code=2)
    assert result["status"] == "bounded" and result["size"] == 144
    assert 0 < result["production_steps"] <= 100_000
    indices = [item["index"] for item in result["trials"]]
    assert len(set(indices)) == len(indices) == 3
    assert [item["index"] for item in other["trials"]] == indices
    path = save(tmp_path / "sample.json", result)
    check = invoke(capsys, "inspect-optimum", source, path, *symbolic)
    assert check["status"] == "checked" and check["result_status"] == "bounded"


def test_empty_domain_and_refused_proof_export(capsys, tmp_path):
    empty = domain(tmp_path, 7, 3)
    result = invoke(capsys, "optimize", empty)
    assert result["status"] == "empty" and result["proof"] is None
    receipt = save(tmp_path / "empty.json", result)
    assert invoke(capsys, "inspect-optimum", empty, receipt)["result_status"] == "empty"
    export = invoke(capsys, "optimize", empty, "--format", "proof", code=2)
    assert export["status"] == "empty"
    refused = invoke(capsys, "optimize", A2, "--max-domain-steps", 0, "--format", "proof", code=2)
    assert refused["status"] == "budget_exhausted" and refused["proof"] is None
    assert invoke(capsys, "optimize", A2, "--index", "true", code=2)["status"] == "invalid_request"
    receipt.write_text('{"proof":null,"proof":{}}', encoding="utf-8")
    assert invoke(capsys, "inspect-optimum", A2, receipt, code=2)["status"] == "invalid_request"


def test_combine_three_saved_inputs_without_sampling_or_search(capsys, tmp_path, monkeypatch):
    from qeclang.analysis import divisor_bound
    from qeclang.constructions import cyclic_domain
    from qeclang.experiments import cyclic_portfolio, domain_optimum

    selected = invoke(capsys, "select", A3, 29973)
    choice = save(tmp_path / "choice.json", selected)
    bound = save(tmp_path / "bound.json", invoke(capsys, "bound", A3))
    source = save(tmp_path / "lift.json", selected["construction"])
    assert main(["cyclic-portfolio", "run", str(source)]) == 0
    portfolio = save(tmp_path / "portfolio.json", json.loads(capsys.readouterr().out))
    foreign = save(tmp_path / "other.json", invoke(capsys, "select", A2, 34))

    def forbidden(*args, **kwargs):
        raise AssertionError("combining archived evidence must not start a new search")

    monkeypatch.setattr(domain_optimum, "optimize_cyclic_domain", forbidden)
    monkeypatch.setattr(cyclic_domain, "build_cyclic_domain", forbidden)
    monkeypatch.setattr(divisor_bound, "certify_divisor_bound", forbidden)
    monkeypatch.setattr(cyclic_portfolio, "certify_cyclic_portfolio", forbidden)
    result = invoke(capsys, "combine", A3, choice, bound, portfolio)
    assert result["status"] == "optimal" and result["maximum"] == 8
    path = save(tmp_path / "proof.json", result)
    assert invoke(capsys, "inspect-optimum", A3, path)["maximum"] == 8
    swapped = invoke(capsys, "combine", A3, foreign, bound, portfolio, code=2)
    assert swapped["status"] == "invalid_record"
