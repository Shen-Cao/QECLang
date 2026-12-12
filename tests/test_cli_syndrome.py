import json
from pathlib import Path

from qeclang.analysis.certificate_io import presentation_fingerprint
from qeclang.cli import main
from qeclang.constructions import LiftedProduct, records
from qeclang.decoding.branch import BranchDecoder, BranchResult
from qeclang.io import dump


WINNER = Path(__file__).parents[1] / "examples" / "constructions" / "cyclic_126_30_10.json"
OBSERVED = ("--sx", "0x12047144800a0ae8", "--sz", "0x1018d001004000")


def invoke(capsys, *args, code=0):
    assert main(["decode-syndrome", *map(str, args)]) == code
    return json.loads(capsys.readouterr().out)


def asymmetric(path):
    path.write_text(json.dumps(dict(schema="qeclang.code.v1", kind="css", n=4,
                                    hx=[[0, 1], [1, 2]], hz=[[0, 1, 2], [3], [3]])), encoding="utf-8")
    return path


def test_decode_ordered_126_qubit_observation_and_packed_source(tmp_path, capsys):
    row = invoke(capsys, WINNER, *OBSERVED, "--max-weight", 6)
    assert row["schema"] == "qeclang.css_branch_decode.v1"
    assert row["status"] == "found" and row["success"] and row["logical_success"] is None
    code = records.load(WINNER).lower()
    assert row["source"] == presentation_fingerprint(code)
    x, z = (int(row["correction"][sector], 16) for sector in ("x", "z"))
    sx = sum(((check & z).bit_count() % 2) << i for i, check in enumerate(code.hx.rows))
    sz = sum(((check & x).bit_count() % 2) << i for i, check in enumerate(code.hz.rows))
    assert (sx, sz) == (int(OBSERVED[1], 16), int(OBSERVED[3], 16))
    assert row["x"]["verified"] and row["z"]["verified"]
    assert (row["x"]["weight"], row["z"]["weight"]) == (2, 6)
    assert (x | z).bit_count() == row["correction"]["weight"]
    assert row["configuration"]["z"]["max_weight"] == 6
    packed = tmp_path / "packed.json"
    dump(code, packed)
    assert invoke(capsys, packed, *OBSERVED, "--max-weight", 6) == row


def test_incomplete_sector_preserves_only_verified_corrections(capsys):
    capped = invoke(capsys, WINNER, *OBSERVED, "--max-weight", 5, code=2)
    assert capped["status"] == "weight_limit" and capped["x"]["status"] == "found"
    assert capped["z"]["status"] == "weight_limit" and capped["z"]["error"] is None
    full = invoke(capsys, WINNER, *OBSERVED, "--max-weight", 6)
    nodes = full["z"]["nodes"]
    limited = invoke(capsys, WINNER, *OBSERVED, "--max-weight", 6, "--max-nodes", nodes-1, code=2)
    assert limited["status"] == limited["z"]["status"] == "budget_exhausted"
    assert limited["z"]["nodes"] == limited["limits"]["max_nodes"] == nodes-1
    assert limited["x"]["verified"] and not limited["z"]["verified"]
    for partial in (capped, limited):
        assert not partial["success"] and partial["correction"] is None
        assert partial["x"]["error"] == full["x"]["error"]


def test_syndrome_widths_and_weight_radii_apply_independently(tmp_path, capsys):
    path = asymmetric(tmp_path / "code.json")
    row = invoke(capsys, path, "--sx", "0x03", "--sz", "0x6", "--max-weight", 1)
    assert row["correction"] == {"x": "0x8", "z": "0x2", "weight": 2}
    assert (row["sx"], row["sz"]) == ("0x3", "0x6")
    inconsistent = invoke(capsys, path, "--sx", "0x3", "--sz", "0x2", "--max-weight", 4, code=2)
    assert inconsistent["x"]["status"] == "weight_limit" and inconsistent["z"]["status"] == "found"
    zero = invoke(capsys, path, "--sx", "0x0", "--sz", "0x0", "--max-weight", 0)
    assert zero["correction"] == {"x": "0x0", "z": "0x0", "weight": 0}
    for sx, sz in (("0x4", "0x0"), ("0x1", "0x8"), ("0x", "0x0"), ("1", "0x0"), ("0x_1", "0x0")):
        bad = invoke(capsys, path, "--sx", sx, "--sz", sz, "--max-weight", 1, code=2)
        assert bad["status"] == "invalid_request"


def test_configuration_and_admission_guards(capsys, monkeypatch):
    args = (WINNER, *OBSERVED, "--max-weight", 6)
    assert invoke(capsys, *args, "--max-bits", 0, code=2)["status"] == "budget_exhausted"
    assert invoke(capsys, *args, "--max-nodes", -1, code=2)["status"] == "invalid_request"

    def forbidden(*args, **kwargs):
        raise AssertionError("invalid or unadmitted input reached cyclic expansion")

    monkeypatch.setattr(LiftedProduct, "lower", forbidden)
    for option in ("--max-input-bytes", "--max-variables", "--max-checks", "--max-edges",
                   "--max-matrix-bits", "--max-lift-comparison-units"):
        assert invoke(capsys, *args, option, 0, code=2)["status"] == "budget_exhausted", option
    assert invoke(capsys, *args, "--max-weight", 127, code=2)["status"] == "invalid_request"


def test_corrupt_sector_result_fails_closed(tmp_path, capsys, monkeypatch):
    source = asymmetric(tmp_path / "code.json")
    monkeypatch.setattr(BranchDecoder, "decode", lambda *args: BranchResult(0, 0, 1, "found"))
    result = invoke(capsys, source, "--sx", "0x0", "--sz", "0x1", "--max-weight", 1, code=2)
    assert result["status"] == "verification_failed" and "correction" not in result
