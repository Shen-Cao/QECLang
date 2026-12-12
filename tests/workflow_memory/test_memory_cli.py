import json
from pathlib import Path

from qeclang.cli import main
from qeclang.workflow.budget import MEMORY_COUNTERS, MEMORY_OPTIONS


EXAMPLES = Path(__file__).resolve().parents[2] / "examples" / "programs"
PROGRAM = EXAMPLES / "memory_pair.json"


def invoke(capsys, *args, code=0, command="run"):
    assert main([command, *map(str, args)]) == code
    return json.loads(capsys.readouterr().out)


def save(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


def flag(key):
    return "--max-" + key.replace("_", "-")


def test_run_replay_and_inspect_with_exact_work_and_peak_limits(capsys, tmp_path):
    default = invoke(capsys, PROGRAM)
    ledger = default["ledger"]
    costs = {name: ledger["used" if name in MEMORY_COUNTERS else "peak_requested"][name]
             for name in MEMORY_OPTIONS}
    assert costs["memory_total_nodes"] == 512 and all(value > 0 for value in costs.values())
    caps = [value for key, amount in costs.items() for value in (flag(key), amount)]
    options = [*caps, "--max-cyclic-algebra-steps", 0, "--max-candidates", 0]
    run = invoke(capsys, PROGRAM, *options)
    assert run["outputs"] == default["outputs"]
    assert all(run["ledger"]["limits"]["max_" + key] == cost for key, cost in costs.items())
    path = save(tmp_path / "run.json", run)
    assert invoke(capsys, PROGRAM, "--replay", path, *options)["matches"]
    assert not invoke(capsys, PROGRAM, "--replay", path, code=2)["matches"]
    inspected = invoke(capsys, PROGRAM, "--inspect", path, *options)
    claim, = inspected["claims"]
    assert claim["scope"] == "fixed_sample" and claim["node"] == "pair"
    assert claim["statistics"]["trials"] == 8
    assert all(inspected["reader_usage"][key] == costs[key] for key in MEMORY_COUNTERS)


def test_resource_controls_govern_both_execution_and_independent_inspection(capsys, tmp_path):
    saved = save(tmp_path / "saved.json", invoke(capsys, PROGRAM))
    for key in MEMORY_OPTIONS:
        short = invoke(capsys, PROGRAM, flag(key), 0, code=2)
        assert short["status"] == "budget_exhausted" and short["trace"][-1]["resource"] == key
        assert set(short["outputs"]) == {"code"}
        denied = invoke(capsys, PROGRAM, "--inspect", saved, flag(key), 0, code=2)
        assert denied["status"] == "budget_exhausted" and not denied["claims"], key
    limited = invoke(capsys, PROGRAM, "--max-memory-trials", 7, code=2)
    path = save(tmp_path / "limited.json", limited)
    prefix = invoke(capsys, PROGRAM, "--inspect", path, "--allow-prefix")
    assert prefix["status"] == "checked_prefix" and prefix["checked_prefix_nodes"] == ["seeds", "code"]
    assert invoke(capsys, PROGRAM, "--max-memory-trials", -1, code=2)["status"] == "invalid_request"


def test_import_standalone_memory_receipt_and_check_in_workflow(capsys, tmp_path):
    data = json.loads(PROGRAM.read_text(encoding="utf-8"))
    source = save(tmp_path / "lift.json", data["nodes"][0]["params"]["construction"])
    params = data["nodes"][-1]["params"]
    request = save(tmp_path / "request.json", params["request"])
    receipt = invoke(capsys, "run", source, source, request, command="memory-pair")
    params["receipt"] = receipt
    data["nodes"][-1]["op"] = "css.import_memory_pair"
    imported = save(tmp_path / "import.json", data)
    run = invoke(capsys, imported, "--no-relation-checks")
    assert run["outputs"]["pair"] == invoke(capsys, PROGRAM)["outputs"]["pair"]
    path = save(tmp_path / "run.json", run)
    review = invoke(capsys, imported, "--inspect", path)
    assert review["claims"][0]["receipt_id"] == receipt["receipt_id"]
    assert review["claims"][0]["outcomes"] == receipt["outcomes"]


def test_unrelated_cli_programs_keep_existing_limit_shapes(capsys):
    for options in ((), ("--max-cyclic-algebra-steps", 0)):
        row = invoke(capsys, EXAMPLES / "cyclic_rank.json", *options)
        limits = row["ledger"]["limits"]
        assert not any(key.startswith("max_memory_") for key in limits)
        assert ("max_cyclic_algebra_steps" in limits) == bool(options)


def test_archive_reader_caps_are_independent_and_do_not_change_saved_measurements(capsys, tmp_path):
    database = tmp_path/"memory.sqlite"
    run = invoke(capsys, PROGRAM)
    path = save(tmp_path/"run.json", run)
    put = ("put", database, PROGRAM, path)
    cap = "--max-reader-memory-total-nodes"
    refused = invoke(capsys, *put, cap, 511, command="archive", code=2)
    assert refused["status"] == "refused" and refused["inspection"]["status"] == "budget_exhausted"
    saved = invoke(capsys, *put, cap, 512, command="archive")
    assert saved["inserted"]
    get = ("get", database, saved["bundle_id"])
    refused = invoke(capsys, *get, "--max-reader-memory-trials", 7, command="archive", code=2)
    assert refused["status"] == "refused" and not refused["inspection"]["claims"]
    read = invoke(capsys, *get, cap, 512, "--max-reader-cyclic-algebra-steps", 0,
                  "--include-record", command="archive")
    assert read["run"] == run and read["inspection"] == saved["inspection"]
