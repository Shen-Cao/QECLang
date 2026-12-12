import json

from qeclang.cli import main


NO_MATRICES = ("--max-axis", 0, "--max-matrix-bits", 0)


def invoke(capsys, *args, code=0, command="portfolio-study"):
    assert main([command, *map(str, args)]) == code
    return json.loads(capsys.readouterr().out)


def test_run_resume_read_and_audit_symbolic_proposals(tmp_path, capsys):
    db = tmp_path / "study.sqlite"
    run = ("run", db, "--lift", 13, "--terms", 2, "--seed", 104729, "--region-seed", 17,
           "--strategy", "mutate", "--identity", "affine", "--restart-interval", 5,
           "--max-evaluations", 3, "--max-steps", 200, "--max-total-steps", 500, *NO_MATRICES)
    assert invoke(capsys, *run, "--trials", 2)["trials"] == 2
    result = invoke(capsys, *run, "--trials", 7)
    assert result["trials"] == 7 and 1 <= result["evaluations"] <= 3
    assert 0 < result["production_steps"] <= 500 and "exclusion_steps" not in result
    assert invoke(capsys, "summary", db)["pareto"] == result["pareto"]
    assert invoke(capsys, "summary", db, "--max-frontier", 0)["pareto"] == []
    first = invoke(capsys, "trial", db, "--trial", 0)
    config = first["config"]
    assert config["seed"] == 104729 and config["portfolio"]["physical"]["seed"] == 17
    assert first["effective_production_steps"] == 200
    assert first["score"]["production_steps"] == first["evaluation_steps"]
    assert first["score"]["receipt"]["distance"] == 4
    assert invoke(capsys, "audit", db, *NO_MATRICES)["status"] == "checked"
    for verb in (("trial", db, "--trial", 0), ("audit", db)):
        assert invoke(capsys, *verb, "--max-input-bytes", 8, code=2)["status"] == "budget_exhausted"
    assert invoke(capsys, "trial", db, "--trial", 7, code=2)["status"] == "not_found"
    changed = invoke(capsys, *run, "--trials", 8, "--region-seed", 19, code=2)
    assert changed["status"] == "invalid_request" and invoke(capsys, "summary", db)["trials"] == 7


def test_fresh_audit_limits_and_study_wide_production_ceiling(tmp_path, capsys):
    db = tmp_path / "layers.sqlite"
    invoke(capsys, "run", db, "--lift", 11, "--terms", 4, "--seed", 104729, "--trials", 1,
           "--max-steps", 50_000, "--max-total-steps", 40_000, "--max-orbit-work", 0, *NO_MATRICES)
    row = invoke(capsys, "trial", db, "--trial", 0)
    assert row["effective_production_steps"] == 40_000
    receipt = row["score"]["receipt"]
    assert receipt["limits"]["max_orbit_work"] == 0 and receipt["lower_bound"] >= 4
    audit = ("audit", db, *NO_MATRICES)
    assert invoke(capsys, *audit)["status"] == "checked"
    for limit in ("--max-reader-exclusion-steps", "--max-cyclic-algebra-steps",
                  "--max-proposal-sites", "--max-affine-steps"):
        blocked = invoke(capsys, *audit, limit, 0, code=2)
        assert blocked["status"] == "budget_exhausted", limit


def test_physical_proof_requires_reader_matrix_admission(tmp_path, capsys):
    db = tmp_path / "physical.sqlite"
    invoke(capsys, "run", db, "--lift", 13, "--terms", 4, "--seed", 104729, "--trials", 1,
           "--max-steps", 50_000, "--regions", 2, "--region-seed", 17)
    assert invoke(capsys, "trial", db, "--trial", 0)["score"]["receipt"]["distance"] == 5
    assert invoke(capsys, "audit", db)["status"] == "checked"
    limited = invoke(capsys, "audit", db, *NO_MATRICES, code=2)
    assert limited["status"] == "budget_exhausted"


def test_storage_refusal_and_legacy_study_isolation(tmp_path, capsys):
    domain = ("--lift", 7, "--terms", 2, "--trials", 1)
    stopped = invoke(capsys, "run", tmp_path / "small.sqlite", *domain, "--max-storage-bytes", 0, code=2)
    assert stopped["stop_reason"] == "storage_limit" and stopped["trials"] == 0
    legacy = tmp_path / "checked.sqlite"
    old = invoke(capsys, "run", legacy, *domain, command="checked-study")
    assert "exclusion_steps" in old and "production_steps" not in old
    assert invoke(capsys, "run", legacy, *domain, code=2)["status"] == "invalid_request"
    assert invoke(capsys, "audit", legacy, command="checked-study")["status"] == "checked"
