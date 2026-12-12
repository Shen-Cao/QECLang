import json
from itertools import combinations

import pytest

from qeclang.cli import main
from qeclang.commands import simplex_gap
from qeclang.constructions.simplex_product import simplex_repetition
from qeclang.decoding.simplex import decode_simplex_product


def _decode(capsys, path, *options, code=0):
    args = ["simplex-gap", "decode", "--m", "2", "--length", "3", str(path), *map(str, options)]
    assert main(args) == code
    wire = capsys.readouterr().out
    result = json.loads(wire)
    assert wire == json.dumps(result, sort_keys=True, separators=(",", ":")) + "\n"
    return result


def test_trellis_closes_a_multislice_gap_with_all_physical_minimizers(tmp_path, capsys):
    path = tmp_path / "sx.json"
    path.write_text("[0,2]")
    baseline = _decode(capsys, path)
    assert baseline == _decode(capsys, path, "--method", "projection", "--max-bits", 0)
    assert baseline == decode_simplex_product(2, [0, 2], 3)
    assert (baseline["lower_bound"], baseline["upper_bound"]) == (1, 2)
    exact = _decode(capsys, path, "--method", "trellis")
    assert exact["schema"] == "qeclang.simplex_trellis.v1"
    assert exact["status"] == "exact" and exact["method"] == "chain_trellis"
    assert exact["minimum_weight"] == exact["lower_bound"] == exact["upper_bound"] == 2
    assert exact["optimal_labels"] == list(range(4)) and exact["logical_classes"] == 4
    assert exact["label"] in exact["optimal_labels"]
    checks = simplex_repetition(2, 3).hx
    solutions = [list(sites) for sites in combinations(range(checks.ncols), 2)
                 if checks.matvec(sum(1 << i for i in sites)) == 5]
    assert exact["multiplicity"] == len(solutions) == 10
    assert exact["correction"] in solutions
    path.write_text('{"sx":[0,2]}')
    assert _decode(capsys, path, "--method", "trellis") == exact
    auto = _decode(capsys, path, "--method", "auto")
    assert auto["trellis_status"] == "completed" and auto["projection_work"] == baseline["walsh_work"]
    assert all(auto[k] == exact[k] for k in ("minimum_weight", "multiplicity", "optimal_labels", "correction"))


def test_direct_trellis_uses_its_own_smaller_state_space(tmp_path, capsys):
    path = tmp_path / "sx.json"
    path.write_text("[0,2]")
    args = ("--method", "trellis", "--max-states", 2, "--max-work", 24, "--max-count-bits", 4)
    result = _decode(capsys, path, *args)
    assert (result["states"], result["work"], result["multiplicity"]) == (2, 24, 10)
    assert _decode(capsys, path, *args, "--max-bits", result["payload_bits"]) == result
    short = _decode(capsys, path, *args, "--max-bits", result["payload_bits"]-1, code=2)
    assert short["status"] == "budget_exhausted"
    assert _decode(capsys, path, "--max-states", 2, code=2)["status"] == "budget_exhausted"


@pytest.mark.parametrize("flag,amount", [("--max-bits", 0), ("--max-count-bits", 1), ("--max-work", 66)])
def test_auto_preserves_the_checked_projection_when_trellis_refuses(tmp_path, capsys, flag, amount):
    path = tmp_path / "sx.json"
    path.write_text("[0,2]")
    projection = _decode(capsys, path)
    partial = _decode(capsys, path, "--method", "auto", flag, amount)
    assert partial["trellis_status"] == "budget_exhausted" and partial["trellis_reason"]
    assert all(partial[k] == v for k, v in projection.items())
    if flag != "--max-work":
        direct = _decode(capsys, path, "--method", "trellis", flag, amount, code=2)
        assert direct["status"] == "budget_exhausted" and "correction" not in direct


def test_auto_skips_unneeded_trellis_and_preserves_cumulative_work_cap(tmp_path, capsys):
    path = tmp_path / "sx.json"
    path.write_text("[]")
    exact = _decode(capsys, path, "--method", "auto", "--max-bits", 0)
    assert exact["trellis_status"] == "unneeded"
    assert exact["multiplicity"] == exact["logical_classes"] == 1
    path.write_text("[0,2]")
    result = _decode(capsys, path, "--method", "auto", "--max-work", 65, code=2)
    assert result["status"] == "budget_exhausted"


def test_trellis_preflight_and_strict_request_limits(capsys, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("read an unadmitted syndrome")

    monkeypatch.setattr(simplex_gap, "load_json", forbidden)
    for key in ("--max-sites", "--max-work", "--max-states", "--max-bits", "--max-count-bits"):
        refused = _decode(capsys, "unused", "--method", "trellis", key, 0, code=2)
        assert refused["status"] == "budget_exhausted"
    for key, bad in (("--max-bits", -1), ("--max-bits", "true"), ("--max-count-bits", 4097)):
        refused = _decode(capsys, "unused", "--method", "trellis", key, bad, code=2)
        assert refused["status"] == "invalid_request"


@pytest.mark.parametrize("method", ["auto", "trellis"])
def test_methods_reject_extra_fields_bad_indices_and_oversize_files(tmp_path, capsys, method):
    path = tmp_path / "sx.json"
    for value in ('{"sx":[0],"extra":0}', "[true]", "[2,0]", "[3]", "[0,0]"):
        path.write_text(value)
        assert _decode(capsys, path, "--method", method, code=2)["status"] == "invalid_request"
    assert _decode(capsys, path, "--method", method, "--max-input-bytes", 1, code=2)["status"] == "budget_exhausted"
