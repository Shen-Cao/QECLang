"""Synthetic trial pairs for the four branch-study comparisons."""
from hashlib import sha256
from importlib import import_module
import json
from pathlib import Path

import pytest

from qeclang.decoding.paired_stats import paired_failure_statistics


@pytest.fixture
def compare(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "scripts"))
    return import_module("branch_study.comparison").compare


def _row(index, original, refined):
    def arm(failed):
        return {"outcome": "logical_failure" if failed else "success"}

    trial = dict(trial_index=index, error={"x": hex(index), "z": hex(2*index)},
                 source=arm(original), target=arm(refined))
    return dict(schema="qeclang.bp_branch_trial.v1", trial=trial, sectors={"x": {}, "z": {}})


def _bytes(row):
    return (json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def _pair(tmp_path):
    paths = tmp_path / "a2.jsonl", tmp_path / "target.jsonl"
    for path, values in zip(paths, ("00 01 00 10 11 10", "11 10 11 00 10 11"), strict=True):
        path.write_bytes(b"".join(_bytes(_row(i, int(a), int(b))) for i, (a, b) in enumerate(values.split())))
    return paths


def _inputs(left, right):
    return dict(a2_digest=sha256(left.read_bytes()).hexdigest(),
                target_digest=sha256(right.read_bytes()).hexdigest(), trials=6, confidence=0.994)


def test_all_four_joint_tables_and_swapped_code_order(tmp_path, compare):
    paths = _pair(tmp_path)
    result = compare(*paths, **_inputs(*paths))
    expected = {"a2_refinement": (2, 1, 2, 1), "target_refinement": (1, 0, 2, 3),
                "original_codes": (0, 3, 1, 2), "refined_codes": (1, 3, 2, 0)}
    assert result == {name: paired_failure_statistics(*bins, confidence=0.994)
                      for name, bins in expected.items()}
    swapped = compare(*paths[::-1], **_inputs(*paths[::-1]))
    assert swapped["target_refinement"] == result["a2_refinement"]
    assert swapped["a2_refinement"] == result["target_refinement"]
    for name in ("original_codes", "refined_codes"):
        assert swapped[name]["difference_target_minus_source"] == -result[name]["difference_target_minus_source"]
        low, high = result[name]["difference_interval"]
        assert swapped[name]["difference_interval"] == pytest.approx([-high, -low])


def test_changed_outcome_or_swapped_files_require_fresh_audits(tmp_path, compare):
    paths = _pair(tmp_path)
    policy = _inputs(*paths)
    with pytest.raises(ValueError, match="digest"):
        compare(*paths[::-1], **policy)
    left, _ = paths
    rows = left.read_bytes().splitlines(keepends=True)
    rows[0] = _bytes(_row(0, True, False))
    left.write_bytes(b"".join(rows))
    with pytest.raises(ValueError, match="digest"):
        compare(*paths, **policy)


@pytest.mark.parametrize("case", ["missing", "extra", "missing_lf", "crlf", "space", "duplicate", "utf8",
                                  "schema", "error", "mask", "outcome", "index", "boolean_index", "swapped"])
def test_rehashed_malformed_or_misaligned_trials(tmp_path, compare, case):
    paths = _pair(tmp_path)
    right = paths[1]
    lines = right.read_bytes().splitlines(keepends=True)
    if case == "missing":
        lines.pop()
    elif case == "extra":
        lines.append(b"\n")
    elif case == "missing_lf":
        lines[-1] = lines[-1].rstrip()
    elif case == "crlf":
        lines[0] = lines[0].rstrip() + b"\r\n"
    elif case == "space":
        lines[0] = b" " + lines[0]
    elif case == "duplicate":
        lines[0] = b'{"schema":"duplicate",' + lines[0][1:]
    elif case == "utf8":
        lines[0] = lines[0].replace(b"{}", '{"label":"é"}'.encode("utf-8"))
    elif case == "swapped":
        lines[1], lines[2] = lines[2], lines[1]
    else:
        row = json.loads(lines[0])
        trial = row["trial"]
        if case == "schema":
            row["schema"] = "qeclang.order63_shot.v1"
        elif case == "error":
            trial["error"]["x"] = "0x1"
        elif case == "mask":
            trial["error"]["z"] = False
        elif case == "outcome":
            trial["target"]["outcome"] = "decoder_failure"
        elif case == "index":
            trial["trial_index"] = 1
        else:
            trial["trial_index"] = False
        lines[0] = _bytes(row)
    right.write_bytes(b"".join(lines))
    with pytest.raises(ValueError):
        compare(*paths, **_inputs(*paths))


def test_row_limit_includes_the_newline(tmp_path, compare):
    paths = _pair(tmp_path)
    left = paths[0]
    lines = left.read_bytes().splitlines(keepends=True)
    first = json.loads(lines[0])
    first["sectors"]["x"]["padding"] = ""
    first["sectors"]["x"]["padding"] = "a" * (16384 - len(_bytes(first)))
    lines[0] = _bytes(first)
    left.write_bytes(b"".join(lines))
    assert compare(*paths, **_inputs(*paths))["a2_refinement"]["trials"] == 6
    first["sectors"]["x"]["padding"] += "a"
    lines[0] = _bytes(first)
    left.write_bytes(b"".join(lines))
    with pytest.raises(ValueError, match="oversized"):
        compare(*paths, **_inputs(*paths))
