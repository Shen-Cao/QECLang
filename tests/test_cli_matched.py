import json
from pathlib import Path

from qeclang.algebra import BinaryMatrix
from qeclang.cli import main
from qeclang.codes import CSSCode
from qeclang.constructions import LiftedProduct, five_qubit, records, steane
from qeclang.io import dump
from qeclang.workflow.lift_relations import comparison_units


EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "constructions"
A2 = EXAMPLES / "generalized_bicycle_a2.json"
WINNER = EXAMPLES / "cyclic_126_30_10.json"
SAMPLE = ("--probability", 0.05, "--trials", 3, "--iterations", 3, "--seed", 7)


def invoke(capsys, *args, code=0, command="decode-matched"):
    assert main([command, *map(str, args)]) == code
    return json.loads(capsys.readouterr().out)


def test_same_site_errors_on_distinct_126_qubit_codes(tmp_path, capsys):
    native = tmp_path / "a2.json"
    dump(records.load(A2).lower(), native)
    result = invoke(capsys, A2, WINNER, *SAMPLE)
    assert result["schema"] == "qeclang.matched_css_memory.v1"
    assert (result["n"], result["source_k"], result["target_k"]) == (126, 28, 30)
    assert result["coupling"] == "identical_site_errors"
    assert result["logical_analysis"] == "validated_local_frames"
    assert sum(sum(row.values()) for row in result["outcomes"].values()) == 3
    mixed = invoke(capsys, native, WINNER, *SAMPLE)
    reversed_arms = invoke(capsys, WINNER, native, *SAMPLE)
    assert mixed["source"] == result["source"] == reversed_arms["target"]
    assert mixed["stream_sha256"] == result["stream_sha256"] == reversed_arms["stream_sha256"]
    assert mixed["outcomes"] == result["outcomes"]
    for source, counts in result["outcomes"].items():
        for target, n in counts.items():
            assert reversed_arms["outcomes"][target][source] == n


def test_unrelated_css_frames_do_not_weaken_paired_relation_checks(tmp_path, capsys):
    source, target, relation = tmp_path / "source.json", tmp_path / "target.json", tmp_path / "map.json"
    dump(steane(), source)
    empty = BinaryMatrix((), 7)
    dump(CSSCode(empty, empty), target)
    result = invoke(capsys, source, target, *SAMPLE, "--confidence", 0.9)
    assert (result["source_k"], result["target_k"]) == (1, 7)
    assert result["statistics"]["confidence"] == 0.9
    mapping = invoke(capsys, "compare", source, source, "--emit-relation", command="catalog")
    relation.write_text(json.dumps(mapping), encoding="utf-8")
    bad = invoke(capsys, source, target, relation, *SAMPLE, command="decode-pair", code=2)
    assert bad["status"] == "invalid_request"


def test_shape_edges_and_shared_comparison_cost_precede_expansion(capsys, monkeypatch):
    units = sum(comparison_units(records.load(path)) for path in (A2, WINNER))
    caps = {"--max-qubits": 126, "--max-checks": 63, "--max-edges": 630, "--max-matrix-bits": 19845,
            "--max-frame-bits": 47628, "--max-lift-comparison-units": units}
    request = (A2, WINNER, *SAMPLE)
    success = invoke(capsys, *request, *(arg for pair in caps.items() for arg in pair), "--max-site-draws", 378)
    assert success["trials"] == 3

    def forbidden(*args, **kwargs):
        raise AssertionError("unadmitted construction expanded")

    monkeypatch.setattr(LiftedProduct, "lower", forbidden)
    for flag, cap in caps.items():
        assert invoke(capsys, *request, flag, cap-1, code=2)["status"] == "budget_exhausted"
    short = EXAMPLES / "shift_orbits_15.json"
    assert invoke(capsys, A2, short, *SAMPLE, code=2)["status"] == "invalid_request"
    noncyclic = EXAMPLES / "binomial_rectangle.json"
    assert invoke(capsys, noncyclic, noncyclic, *SAMPLE, code=2)["status"] == "invalid_request"


def test_manifest_row_order_must_match_seed_action(capsys, monkeypatch):
    code = records.load(A2).lower()

    def reordered(*args, **kwargs):
        return CSSCode(BinaryMatrix(tuple(reversed(code.hx.rows)), code.n), code.hz)

    monkeypatch.setattr(LiftedProduct, "lower", reordered)
    assert invoke(capsys, A2, A2, *SAMPLE, code=2)["status"] == "invalid_request"


def test_invalid_and_budgeted_css_inputs(tmp_path, capsys):
    code = tmp_path / "code.json"
    dump(steane(), code)
    for flag in ("--max-input-bytes", "--max-trials", "--max-iterations", "--max-site-draws",
                 "--max-validation-work", "--max-matrix-bits", "--max-edges"):
        result = invoke(capsys, code, code, *SAMPLE, flag, 0, code=2)
        assert result["status"] == "budget_exhausted", flag
    for flag, value in (("--max-matrix-bits", -1), ("--confidence", 1), ("--probability", "nan")):
        assert invoke(capsys, code, code, *SAMPLE, flag, value, code=2)["status"] == "invalid_request"
    dump(five_qubit(), code)
    assert invoke(capsys, code, code, *SAMPLE, code=2)["status"] == "invalid_request"
    code.write_text('{"kind":"css","kind":"css"}', encoding="utf-8")
    assert invoke(capsys, code, code, *SAMPLE, code=2)["status"] == "invalid_request"
