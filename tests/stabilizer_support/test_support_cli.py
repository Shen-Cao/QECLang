import json
from pathlib import Path

from qeclang import io
from qeclang.algebra import BinaryMatrix
from qeclang.cli import main
from qeclang.codes import CSSCode, Pauli, StabilizerCode
from qeclang.constructions import LiftedProduct, records
from qeclang.experiments.study import _candidate
from qeclang.workflow.lift_relations import comparison_units


def invoke(capsys, *args, code=0):
    assert main(["stabilizer-support", *map(str, args)]) == code
    return json.loads(capsys.readouterr().out)


def save(path, record):
    path.write_text(json.dumps(record), encoding="utf-8")
    return path


def css(path, n, hx, hz=()):
    return save(path, dict(schema="qeclang.code.v1", kind="css", n=n, hx=hx, hz=hz))


def test_same_support_multiplicity_for_signed_and_positive_bell_states(tmp_path, capsys):
    signed = StabilizerCode(2, (Pauli.from_label("-YY"), Pauli.from_label("-XX")))
    left = save(tmp_path / "signed.json", io.to_dict(signed))
    right = css(tmp_path / "css.json", 2, [[0, 1]], [[0, 1]])
    row = invoke(capsys, "profile", left)
    assert row["status"] == "certified" and (row["n"], row["k"]) == (2, 0)
    assert (row["minimum_weight"], row["multiplicity"]) == (2, 3)
    assert row["supports"] == [["0x3", 3]] and row["intersections"] == [[2, 3]]
    report = invoke(capsys, "compare", left, right)
    assert report["status"] == "unresolved"
    path = save(tmp_path / "pair.json", report)
    verdict = invoke(capsys, "inspect-comparison", left, right, path)
    assert verdict["status"] == "checked" and verdict["result_status"] == "unresolved"
    report["status"] = "inequivalent"
    refused = invoke(capsys, "inspect-comparison", left, right, save(path, report), code=2)
    assert refused["status"] == "invalid_record"


def test_equal_minima_and_counts_but_different_intersections(tmp_path, capsys):
    left = css(tmp_path / "disjoint.json", 6, [[0, 1, 2], [3, 4, 5]])
    right = css(tmp_path / "intersecting.json", 6, [[0, 1, 2], [2, 3, 4]])
    result = invoke(capsys, "compare", left, right)
    assert result["status"] == "inequivalent"
    assert result["left"]["intersections"] == [[0, 1]]
    assert result["right"]["intersections"] == [[1, 1]]
    path = save(tmp_path / "comparison.json", result)
    checked = invoke(capsys, "inspect-comparison", left, right, path)
    assert checked["status"] == "checked" and checked["criterion"] == "intersection_histogram"
    swapped = invoke(capsys, "inspect-comparison", right, left, path, code=2)
    assert swapped["status"] == "invalid_record"


def test_free_qubits_and_independent_profile_reader(tmp_path, capsys):
    free = css(tmp_path / "free.json", 3, [])
    result = invoke(capsys, "profile", free)
    assert result["minimum_weight"] is None and result["n"] == result["k"] == 3
    assert result["supports"] == result["intersections"] == []
    code = css(tmp_path / "small.json", 6, [[0, 1, 2], [2, 3, 4]])
    profile = invoke(capsys, "profile", code)
    path = save(tmp_path / "profile.json", profile)
    assert invoke(capsys, "inspect", code, path)["status"] == "checked"
    for limit in ("--max-input-bytes", "--max-steps", "--max-words", "--max-supports",
                  "--max-pairs", "--max-table-entries"):
        capped = invoke(capsys, "inspect", code, path, limit, 0, code=2)
        assert capped["status"] == "budget_exhausted", limit
    profile["multiplicity"] += 1
    assert invoke(capsys, "inspect", code, save(path, profile), code=2)["status"] == "invalid_record"


def test_cyclic_input_requires_admitted_ordered_expansion(tmp_path, capsys, monkeypatch):
    lift = _candidate([0, 1], [0, 1], 3)
    code = lift.lower()
    source = save(tmp_path / "construction.json", records.to_dict(lift))
    native = save(tmp_path / "css.json", io.to_dict(code))
    cost = comparison_units(lift)
    result = invoke(capsys, "profile", source, "--max-lift-comparison-units", cost)
    path = save(tmp_path / "profile.json", result)
    assert invoke(capsys, "inspect", native, path)["status"] == "checked"
    pair = invoke(capsys, "compare", source, source, "--max-lift-comparison-units", 2*cost - 1, code=2)
    assert pair["status"] == "budget_exhausted"

    def reordered(*args, **kwargs):
        return CSSCode(BinaryMatrix(tuple(reversed(code.hx.rows)), code.n), code.hz)

    monkeypatch.setattr(LiftedProduct, "lower", reordered)
    assert invoke(capsys, "profile", source, code=2)["status"] == "invalid_request"

    def forbidden(*args, **kwargs):
        raise AssertionError("lowering ran before physical or comparison checks")

    monkeypatch.setattr(LiftedProduct, "lower", forbidden)
    for option, cap in (("--max-axis", 5), ("--max-matrix-bits", 44), ("--max-lift-comparison-units", cost - 1)):
        assert invoke(capsys, "profile", source, option, cap, code=2)["status"] == "budget_exhausted"


def test_invalid_and_resource_limited_inputs_fail_before_signed_admission(tmp_path, capsys, monkeypatch):
    path = tmp_path / "code.json"
    path.write_text('{"kind":"css","kind":"stabilizer"}', encoding="utf-8")
    assert invoke(capsys, "profile", path, code=2)["status"] == "invalid_request"
    bad = dict(schema="qeclang.code.v1", kind="stabilizer", n=2,
               generators=[dict(x=[0], z=[], phase=p) for p in (0, 2)])
    assert invoke(capsys, "profile", save(path, bad), code=2)["status"] == "invalid_request"
    group = Path(__file__).parents[2] / "examples" / "constructions" / "binomial_rectangle.json"
    assert invoke(capsys, "profile", group, code=2)["status"] == "invalid_request"

    def forbidden(*args, **kwargs):
        raise AssertionError("signed dependency checking ran before admission")

    monkeypatch.setattr(io, "from_dict", forbidden)
    assert invoke(capsys, "profile", path, "--max-matrix-bits", 11, code=2)["status"] == "budget_exhausted"
    assert invoke(capsys, "profile", path, "--max-axis", 1, code=2)["status"] == "budget_exhausted"
    assert invoke(capsys, "profile", path, "--max-table-entries", -1, code=2)["status"] == "invalid_request"
    bad["kind"] = "subsystem"
    assert invoke(capsys, "profile", save(path, bad), code=2)["status"] == "invalid_request"
