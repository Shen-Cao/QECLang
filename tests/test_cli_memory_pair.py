import json

from qeclang.cli import main
from qeclang.constructions import records
from qeclang.experiments.study import _candidate
from qeclang.io import dump
from qeclang.workflow.json_input import canonical_json


def inputs(tmp_path):
    source, target = tmp_path / "lift.json", tmp_path / "css.json"
    records.dump(_candidate([0, 1], [0, 1], 3), source)
    target.write_text(json.dumps(dict(schema="qeclang.code.v1", kind="css", n=6,
                                      hx=[[0, 1, 2]], hz=[[3, 4]])), encoding="utf-8")
    request = tmp_path / "request.json"
    data = dict(schema="qeclang.memory_pair.v1", probability_ppm=75_000, confidence_ppm=950_000,
                trials=4, seed=11, iterations=3, osd_bits=24, source=None,
                target={"max_weight": 2, "max_nodes": 16})
    request.write_text(json.dumps(data), encoding="utf-8")
    return source, target, request


def invoke(capsys, *args, code=0, save=None):
    assert main(["memory-pair", *map(str, args)]) == code
    line = capsys.readouterr().out
    value = json.loads(line)
    assert line == canonical_json(value) + "\n"
    if save is not None:
        save.write_bytes(line.encode("ascii"))
    return value


def test_run_and_replay_under_exact_canonical_size_limit(tmp_path, capsys):
    source, target, request = inputs(tmp_path)
    path = tmp_path / "receipt.json"
    row = invoke(capsys, "run", source, target, request, save=path)
    assert row["schema"] == "qeclang.memory_pair_receipt.v1"
    assert (row["n"], row["source_k"], row["target_k"]) == (6, 2, 4)
    assert row["request"] == json.loads(request.read_text(encoding="utf-8"))
    size = path.stat().st_size - 1
    exact = ("--max-receipt-bytes", size)
    assert invoke(capsys, "run", source, target, request, *exact) == row
    packed = tmp_path / "packed.json"
    dump(records.load(source).lower(), packed)
    verified = invoke(capsys, "inspect", packed, target, request, path, *exact)
    assert verified["status"] == "verified" and verified["statistics"]["trials"] == 4
    for key in ("stream_sha256", "trace_sha256", "outcomes", "source", "target", "receipt_id"):
        assert row[key] == verified[key]
    for command in (("run", source, target, request), ("inspect", source, target, request, path)):
        blocked = invoke(capsys, *command, "--max-receipt-bytes", size-1, code=2)
        assert blocked["status"] == "budget_exhausted"
    path.write_bytes(path.read_bytes() + b"\n")
    assert invoke(capsys, "inspect", packed, target, request, path, *exact, code=2)["status"] == "budget_exhausted"


def test_independent_request_and_ordered_source_bindings(tmp_path, capsys):
    source, target, request = inputs(tmp_path)
    path = tmp_path / "receipt.json"
    row = invoke(capsys, "run", source, target, request, save=path)
    swapped = invoke(capsys, "inspect", target, source, request, path, code=2)
    assert swapped["status"] == "invalid_receipt"
    other = tmp_path / "other.json"
    other.write_text(json.dumps({**row["request"], "seed": 12}), encoding="utf-8")
    assert invoke(capsys, "inspect", source, target, other, path, code=2)["status"] == "invalid_receipt"
    row["trace_sha256"] = "0"*64
    for text in (json.dumps(row), '{"schema":1,"schema":2}', "null"):
        path.write_text(text, encoding="utf-8")
        bad = invoke(capsys, "inspect", source, target, request, path, code=2)
        assert bad["status"] == "invalid_receipt" and "statistics" not in bad


def test_limits_cover_both_decoder_arms_and_cyclic_expansion(tmp_path, capsys):
    args = inputs(tmp_path)
    receipt = tmp_path / "result.json"
    result = invoke(capsys, "run", *args, "--max-total-nodes", 128, save=receipt)
    assert result["costs"]["total_nodes"] == 128
    for cap in ("--max-total-nodes", "--max-branch-bits", "--max-bp-work", "--max-osd-work",
                "--max-input-bytes", "--max-matrix-bits", "--max-lift-comparison-units",
                "--max-frame-bits", "--max-site-draws"):
        failure = invoke(capsys, "inspect", *args, receipt, cap, 0, code=2)
        assert failure["status"] == "budget_exhausted" and "statistics" not in failure, cap
    assert invoke(capsys, "run", *args, "--max-total-nodes", 127, code=2)["status"] == "budget_exhausted"


def test_strict_request_json_and_equal_width(tmp_path, capsys):
    source, target, request = inputs(tmp_path)
    invalid = invoke(capsys, "run", source, target, request, "--max-branch-bits", -1, code=2)
    assert invalid["status"] == "invalid_request"
    wrong = tmp_path / "other.json"
    records.dump(_candidate([0, 1], [0, 1], 4), wrong)
    assert invoke(capsys, "run", wrong, target, request, code=2)["status"] == "invalid_request"
    data = json.loads(request.read_text(encoding="utf-8"))
    for change in (dict(probability_ppm=0.1), dict(seed=True), dict(target={}), dict(confidence_ppm=0)):
        request.write_text(json.dumps({**data, **change}), encoding="utf-8")
        assert invoke(capsys, "run", source, target, request, code=2)["status"] == "invalid_request"
    request.write_text('{"trials":1,"trials":2}', encoding="utf-8")
    assert invoke(capsys, "run", source, target, request, code=2)["status"] == "invalid_request"
