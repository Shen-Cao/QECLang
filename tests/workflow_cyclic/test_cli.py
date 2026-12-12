import json
from pathlib import Path

from qeclang.cli import main


BASE = Path(__file__).parents[2] / "examples" / "constructions"
SOURCE = BASE / "shift_orbits_15.json"
PARENT = BASE / "four_shifted_copies.json"
NO_MATRICES = ("--max-axis", "0", "--max-matrix-bits", "0")


def invoke(capsys, *args, code=0):
    assert main(list(map(str, args))) == code
    return json.loads(capsys.readouterr().out)


def save(path, obj):
    path.write_text(json.dumps(obj), encoding="utf-8")
    return path


def test_cyclic_commands_reuse_one_archived_proof_on_a_new_parent(capsys, tmp_path):
    chart = save(tmp_path / "chart", invoke(capsys, "cyclic-quotient", "certify", SOURCE))
    exclusion = save(tmp_path / "low", invoke(capsys, "cyclic-quotient", "low-weight", SOURCE, chart))
    doc = invoke(capsys, "cyclic-quotient", "program", SOURCE, chart, exclusion)
    program = save(tmp_path / "program", doc)
    run = save(tmp_path / "run", invoke(capsys, "run", program, *NO_MATRICES))
    assert invoke(capsys, "run", program, "--replay", run, *NO_MATRICES)["matches"]
    review = invoke(capsys, "run", program, "--inspect", run, *NO_MATRICES)
    assert review["claims"][-1]["distance"] == 3
    db = tmp_path / "study.db"
    key = invoke(capsys, "archive", "put", db, program, run)["bundle_id"]
    blocked = invoke(capsys, "archive", "get", db, key, "--max-reader-cyclic-algebra-steps", 0, code=2)
    assert blocked["status"] == "refused" and blocked["inspection"]["status"] == "budget_exhausted"
    factor = save(tmp_path / "factor", invoke(capsys, "cyclic-components", "factor", PARENT))
    direct = invoke(capsys, "cyclic-quotient", "program", PARENT, chart, exclusion, "--factor", factor)
    reuse = invoke(capsys, "archive", "reuse-cyclic", db, key, doc["outputs"][0], PARENT, factor)
    claims = []
    for document in (direct, reuse):
        current = save(tmp_path / "transport", document)
        record = save(tmp_path / "result", invoke(capsys, "run", current, *NO_MATRICES))
        claims.append(invoke(capsys, "run", current, "--inspect", record, *NO_MATRICES)["claims"][-1])
    assert claims[0]["evidence"] == claims[1]["evidence"]
    assert [(c["n"], c["k"], c["value"], c["copies"]) for c in claims] == [(120, 16, 3, 4)]*2


def test_only_completed_evidence_survives_a_cli_stop(capsys, tmp_path):
    chart = save(tmp_path / "chart", invoke(capsys, "cyclic-quotient", "certify", SOURCE,
                                            "--format", "certificate"))
    orbit = save(tmp_path / "orbit", invoke(capsys, "cyclic-quotient", "distance", SOURCE, chart))
    p = save(tmp_path / "p", invoke(capsys, "cyclic-quotient", "program", SOURCE, chart, orbit))
    short = invoke(capsys, "run", p, "--max-cyclic-transitions", 0, code=2)
    assert short["status"] == "budget_exhausted" and short["outputs"] == {}
    receipt = save(tmp_path / "receipt", short)
    prefix = invoke(capsys, "run", p, "--inspect", receipt, "--allow-prefix")
    assert prefix["status"] == "checked_prefix" and prefix["claims"][-1]["node"] == "baseline"
    complete = save(receipt, invoke(capsys, "run", p))
    small = invoke(capsys, "run", p, "--inspect", complete, "--max-cyclic-orbit-steps", 0, code=2)
    assert small["status"] == "budget_exhausted" and not small["claims"]
    invalid = invoke(capsys, "cyclic-quotient", "program", SOURCE, chart, chart, code=2)
    assert invalid["status"] == "invalid_request"
