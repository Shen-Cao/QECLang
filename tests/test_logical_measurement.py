"""Offline Steane parity, conditional states, and adversarial source rebinding."""

from fractions import Fraction
from hashlib import sha256
from importlib import import_module
import json
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/logical_measurement.py"
RAW = (ROOT / "examples/logical/steane_zz.json").read_bytes()
PIN = "6dce95f847422aea3d792290520dc1c99e4eec4c4f749f4e03990d711f355127"


def _hash(raw):
    return sha256(raw).hexdigest()


def _wire(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()


def _seal(obj):
    data = dict(schema=obj["schema"], body=obj["body"])
    obj["sha256"] = _hash(_wire(data))
    return _wire(obj)


@pytest.fixture(scope="module")
def api():
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        yield import_module("measurement_checks.reader")
    finally:
        sys.path.pop(0)


@pytest.fixture(scope="module")
def report(api):
    assert _hash(RAW) == PIN
    return api.certify(RAW, PIN)


def test_merged_code_and_frame(report):
    merge = json.loads(report)["body"]["merge"]
    source = json.loads(RAW)["body"]["ssip"]
    assert merge["source"] == _hash(_wire(source))
    b = source["body"]
    assert [merge[k] for k in ("rank_x", "rank_z", "k", "map_rank")] == [6, 9, 2, 14]
    assert merge["pairing"] == [[1, 0], [0, 1]]
    assert b["NewQubits"] == [6, 7, 8] and b["NewXStabs"] == []
    assert b["OldXLogicals"] == [[1, 3, 7, 8, 10, 12, 15, 16]]
    assert b["OldZLogicals"] == [[5, 13, 16]]
    assert b["NewXLogicals"] == [[9, 10, 11, 12]]
    assert b["NewZLogicals"] == [[6, 10, 11, 12, 14, 15, 16]]
    assert merge["old_x_pullback"] == [2, 4, 5, 8, 10, 12]
    assert merge["new_x_pullback"] == [0, 2, 3, 5]
    # Symmetric difference of supports, independently of the matrix backend.
    product = set()
    for i in b["NewZStabs"]:
        product ^= {j for j, bit in enumerate(b["PZ"][i]) if bit}
    assert sorted(product) == merge["joint_merged"] == list(range(6))
    sites = {j for i in product for j, bit in enumerate(b["MergeMap"][i]) if bit}
    assert sorted(sites) == merge["joint_input"] == [1, 4, 6, 8, 11, 13]
    assert merge["difference_z_rows"] == [0, 1, 3, 4]
    assert (
        sorted(sites ^ {0, 1, 4, 5, 7, 8, 11, 12}) == merge["frame_joint"] == [0, 5, 6, 7, 12, 13]
    )


def test_signed_instrument(report):
    b = json.loads(report)["body"]
    phase = b["operations"]["S"]["logical_images"][0]
    assert phase["image"]["label"] == "-YIIIIYY" and phase["image"]["phase"] == 1
    assert phase["logical"]["label"] == "+Y"
    p = b["program"]
    assert [row[1:3] for row in p["events"]] == [
        [0, 57],
        [57, 114],
        [114, 121],
        [121, 133],
        [133, 136],
    ]
    assert p["events"][3][4] == [["CX", i, 14] for i in (0, 5, 6, 7, 12, 13)]
    assert p["events"][4][4] == [["MZ", 14]] and p["discard"] == [14]
    assert p["outputs"] == list(range(14)) and p["available"] == 138
    inst = b["instrument"]
    assert (inst["rank_before"], inst["rank_branch"], inst["k_branch"]) == (12, 13, 1)
    assert inst["meter_pullback"]["z"] == 97 | (97 << 7) | (1 << 14)
    assert [op["label"] for op in inst["axes"]] == [
        "-YIIIIYYXIIIIXX",
        "-XIIIIXXXIIIIXX",
        "+ZIIIIZZIIIIIII",
    ]
    first, second = inst["corrections"]
    assert (first["ready"], second["ready"]) == (138, 141)
    assert first["frame"]["x"] == 0 and second["frame"]["x"] == 97 << 7
    assert first["before"] == first["after"] == second["after"] == inst["parity"]
    assert second["before"]["label"] == "-ZIIIIZZZIIIIZZ"
    assert b["branch_check"]["conditional_data_rank"] == 14


def test_exact_truth_table(report):
    # Logical parity selects amplitudes (a_0 b_s, a_1 b_(1-s)).
    # The axes move with the S gate. Each entry below is a signed Bloch pole.
    oracle = {
        "00": ("+Z", None),
        "01": (None, "+Z"),
        "10": (None, "-Z"),
        "11": ("-Z", None),
        "+0": ("+Z", "-Z"),
        "+1": ("-Z", "+Z"),
        "++": ("+X", "+X"),
        "+-": ("-X", "-X"),
        "-+": ("-X", "-X"),
        "i+": ("+Y", "+Y"),
        "j+": ("-Y", "-Y"),
    }
    truth = json.loads(report)["body"]["truth"]
    assert [r["input"] for r in truth] == list(oracle)
    for row in truth:
        poles = oracle[row["input"]]
        sides = row["branches"]
        assert [entry["s"] for entry in sides] == [0, 1]
        assert sum(Fraction(*entry["probability"]) for entry in sides) == 1
        for s, (entry, pole) in enumerate(zip(sides, poles, strict=True)):
            if pole is None:
                assert entry["probability"] == [0, 1]
                assert entry["before"] is entry["after"] is None
            else:
                assert entry["probability"] == [1, 1 if None in poles else 2]
                v = [0, 0, 0]
                v["XYZ".index(pole[1])] = 1 if pole[0] == "+" else -1
                assert entry["before"] == [(-1) ** s, *v]
                assert entry["after"] == [1, *v]


GUARD = """
import sys,runpy
blocked=("ssip","qldpc","stim","numpy","scipy","galois","numba","port_checks.candidate",
         "port_checks.action","measurement_checks.extract_ssip","measurement_checks.candidate",
         "measurement_checks.producer","memory_checks.producer")
class Block:
    def find_spec(self,name,*args):
        if any(name==n or name.startswith(n+".") for n in blocked):
            raise SystemExit("forbidden import: "+name)
def offline(event,args):
    if event.startswith("socket."):
        raise SystemExit("network access")
assert sys.flags.no_site and sys.flags.isolated
sys.meta_path.insert(0,Block())
sys.addaudithook(offline)
sys.argv=sys.argv[1:]
runpy.run_path(sys.argv[0],run_name="__main__")
"""


def _cli(*args):
    return subprocess.run(
        [sys.executable, "-IBS", "-c", GUARD, SCRIPT, *args], capture_output=True, timeout=12
    )


def _reject(proc, status, reason):
    assert proc.returncode == 1 and not proc.stdout
    assert len(proc.stderr) < 160
    assert json.loads(proc.stderr) == dict(status=status, violation=reason)


def test_isolated_cli(report, tmp_path):
    path, proof = tmp_path / "private-name", tmp_path / "proof"
    export = _cli("export")
    assert export.returncode == 0 and not export.stderr and export.stdout == RAW
    path.write_bytes(export.stdout)
    args = ["--digest", PIN]
    check = _cli("check", path, *args)
    assert check.returncode == 0 and not check.stderr and check.stdout == report
    proof.write_bytes(check.stdout)
    result = _cli("inspect", path, proof, *args)
    assert result.returncode == 0 and not result.stderr
    assert json.loads(result.stdout) == dict(
        status="checked", candidate=PIN, inspection=_hash(report)
    )
    fake = json.loads(report)
    fake["body"]["truth"][0]["branches"][0]["probability"] = [1, 2]
    proof.write_bytes(_seal(fake))
    _reject(_cli("inspect", path, proof, *args), "invalid_candidate", "inspection_mismatch")
    _reject(_cli("check", path, *args, *args), "malformed", "arguments")
    _reject(_cli("check", path, *args, "--max-work", "0"), "budget_exhausted", "work")
    _reject(_cli("check", path, "--digest", "0" * 64), "malformed", "binding")
    _reject(_cli("check", tmp_path / "missing", *args), "input_io", "unreadable")


def test_cli_wire_limits(tmp_path):
    path = tmp_path / "input"
    for raw, status, why in (
        (RAW[:-1], "malformed", "invalid_json"),
        (RAW + b"\n", "malformed", "noncanonical"),
        (b'{"body":{},"body":{}}', "malformed", "invalid_json"),
        (b" " * 250001, "budget_exhausted", "json_limit"),
    ):
        path.write_bytes(raw)
        _reject(_cli("check", path, "--digest", _hash(raw)), status, why)


def test_meter_projection_independently_of_schedule(api):
    # Bypass schedule admission in this unit test. The raw amplitude
    # oracle must itself detect a missing meter interaction.
    p = json.loads(RAW)["body"]["program"]
    gates = [g for event in p["events"][:3] for g in event[4]]
    omitted = p["events"][3][4][:-1]
    with pytest.raises(api.ports.Rejection, match="meter_projection"):
        api.amplitudes.cross_check(
            "++", gates, omitted, p["branches"], [], api.Pauli(0, 97 | (97 << 7)), []
        )


# Every mutation gets a fresh outer pin, including nested SSIP commitments.
@pytest.mark.parametrize(
    "fault,reason",
    [
        ("omit", "parity"),
        ("stabilizer", "parity"),
        ("identity", "parity"),
        ("noncommuting", "parity"),
        ("direction", "parity"),
        ("p_sign", "observable"),
        ("wrong_s", "s_a"),
        ("encoder", "encode_b"),
        ("label", "outcome"),
        ("inverted", "eigenvalue"),
        ("random", "truth_table"),
        ("certain", "truth_table"),
        ("negative_probability", "truth_table"),
        ("impossible", "truth_table"),
        ("missing", "branch_count"),
        ("extra", "branch_count"),
        ("drop_truth", "truth_table"),
        ("swap", "truth_table"),
        ("y_sign", "axes"),
        ("wrong_z", "axes"),
        ("wrong_after", "truth_table"),
        ("frame", "frame"),
        ("xa", "feedforward"),
        ("za", "feedforward"),
        ("early", "early_feedback"),
        ("late", "closure"),
        ("latency", "latency"),
        ("ready", "availability"),
        ("dependency", "dependency"),
        ("clock", "schedule"),
        ("leak", "feedforward"),
        ("unmeasured", "read"),
        ("ancilla", "initialization"),
        ("discard", "discard"),
        ("garbage", "outputs"),
        ("unknown", "program"),
        ("px", "merge_css"),
        ("short", "merge_shape"),
        ("bool", "merge_bit"),
        ("map", "merge_map"),
        ("new", "new_sites"),
        ("new_z", "new_z"),
        ("new_x", "new_x"),
        ("product", "merge_product"),
        ("old", "merge_centralizer"),
        ("pair", "merge_pairing"),
        ("origin", "merge_source"),
        ("frame_pin", "port_source"),
    ],
)
def test_resealed_cli(tmp_path, fault, reason):
    obj = json.loads(RAW)
    b = obj["body"]
    p = b["program"]
    events = p["events"]
    cx = events[3][4]
    sides = p["branches"]
    odd = sides[1]
    truth = b["truth"]
    z = b["ssip"]["body"]
    if fault == "omit":
        cx.pop()
    elif fault == "stabilizer":
        cx[:] = [["CX", q, 14] for q in (0, 2, 4, 6, 1, 1)]
    elif fault == "identity":
        cx[:] = [["CX", 0, 14]] * 6
    elif fault == "noncommuting":
        cx[0][1] = 1
    elif fault == "direction":
        cx[0] = ["CX", 14, 0]
    elif fault == "p_sign":
        p["parity"] = "-" + p["parity"][1:]
    elif fault == "wrong_s":
        events[2][4][1][0] = "S_DAG"
    elif fault == "encoder":
        events[1][4].pop()
    elif fault == "label":
        sides.reverse()
    elif fault == "inverted":
        odd["eigenvalue"] = 1
    elif fault == "random":
        truth[0]["branches"][0]["probability"] = [1, 2]
    elif fault == "certain":
        truth[5]["branches"][1]["probability"] = [1, 1]
    elif fault == "negative_probability":
        truth[0]["branches"][1]["probability"] = [-1, 2]
    elif fault == "impossible":
        truth[0]["branches"][1]["after"] = [1, 0, 0, 1]
    elif fault == "missing":
        sides.pop()
    elif fault == "extra":
        sides.append(odd)
    elif fault == "drop_truth":
        truth.pop()
    elif fault == "swap":
        truth[4]["branches"].reverse()
    elif fault == "y_sign":
        p["axes"]["Y"] = "+" + p["axes"]["Y"][1:]
    elif fault == "wrong_z":
        p["axes"]["Z"] = p["parity"]
    elif fault == "wrong_after":
        truth[-1]["branches"][0]["after"][2] = 1
    elif fault == "frame":
        odd["frame"] = sides[0]["frame"]
    elif fault == "xa":
        odd["gates"] = [["X", q] for q in (0, 5, 6)]
    elif fault == "za":
        odd["gates"] = [["Z", q] for q in (0, 5, 6)]
    elif fault == "early":
        odd["start"] = 137
    elif fault == "late":
        odd["end"] += 1
    elif fault == "latency":
        p["latency"] = 0
    elif fault == "ready":
        p["available"] = 136
    elif fault == "dependency":
        odd["after"] = ["parity"]
    elif fault == "clock":
        events[3][2] = 132
    elif fault == "leak":
        odd["gates"].append(["X", 14])
    elif fault == "unmeasured":
        events[-1][4] = []
    elif fault == "ancilla":
        p["zero"].remove(14)
    elif fault == "discard":
        p["discard"] = [13]
    elif fault == "garbage":
        p["outputs"].append(14)
    elif fault == "unknown":
        p["verified"] = True
    elif fault == "px":
        z["PX"][0][0] ^= 1
    elif fault == "short":
        z["PZ"][0].pop()
    elif fault == "bool":
        z["PX"][0][0] = False
    elif fault == "map":
        z["MergeMap"][0], z["MergeMap"][1] = z["MergeMap"][1], z["MergeMap"][0]
    elif fault == "new":
        z["NewQubits"].pop()
    elif fault == "new_z":
        z["NewZStabs"].reverse()
    elif fault == "new_x":
        z["NewXStabs"] = [0]
    elif fault == "product":
        # Row-equivalent merged code, different product of the declared checks.
        z["PZ"][0] = [a ^ b for a, b in zip(z["PZ"][0], z["PZ"][3], strict=True)]
    elif fault == "old":
        z["OldZLogicals"][0] = [0]
    elif fault == "pair":
        z["NewXLogicals"] = z["OldXLogicals"]
    elif fault == "origin":
        z["version"] = "0.1.2"
    elif fault == "frame_pin":
        b["ports"]["body"]["frame"]["z_logicals"][0] = [1, 4, 6]
        _seal(b["ports"])
    else:
        pytest.fail(fault)
    _seal(b["ssip"])
    raw = _seal(obj)
    assert raw != RAW
    path = tmp_path / "resealed.json"
    path.write_bytes(raw)
    proc = _cli("check", path, "--digest", _hash(raw))
    status = (
        "malformed"
        if reason
        in {"branch_count", "program", "merge_shape", "merge_bit", "merge_source", "port_source"}
        else "invalid_candidate"
    )
    _reject(proc, status, reason)


def test_limits(api, report):
    assert api.certify(RAW, PIN, max_work=832160) == report
    for limit in (0, 832159):
        with pytest.raises(api.ports.Rejection, match="work") as exc:
            api.inspect(RAW, PIN, report, max_work=limit)
        assert exc.value.status == "budget_exhausted"
    for limit in (-1, True, 2.0, 2_000_001):
        with pytest.raises(api.ports.Rejection, match="limit"):
            api.certify(RAW, PIN, max_work=limit)
    with pytest.raises(api.ports.Rejection, match="immutable_input"):
        api.certify(bytearray(RAW), PIN)
    for bad in (
        b" " * 250001,
        b"[" * 25 + b"]" * 25,
        _wire([0] * 30000),
        _wire("a" * 513),
        _wire(1 << 64),
    ):
        with pytest.raises(api.ports.Rejection, match="json_limit") as e:
            api.certify(bad, _hash(bad))
        assert e.value.status == "budget_exhausted"
    with pytest.raises(api.ports.Rejection, match="json_limit"):
        api.inspect(RAW, PIN, b" " * 500001)


def test_bad_wire(api, report):
    for bad in (RAW + b"\n", RAW[:-1], b'{"x":1,"x":2}', b'{"x":NaN}', b'{"x":1e400}', b"\xff"):
        with pytest.raises(api.ports.Rejection, match="invalid_json|noncanonical"):
            api.certify(bad, _hash(bad))
    obj = json.loads(RAW)
    obj["schema"] += ".unknown"
    bad = _seal(obj)
    with pytest.raises(api.ports.Rejection, match="schema") as e:
        api.certify(bad, _hash(bad))
    assert e.value.status == "unsupported"
    obj = json.loads(RAW)
    obj["body"]["ssip"]["sha256"] = "f" * 64
    bad = _seal(obj)
    with pytest.raises(api.ports.Rejection, match="merge_digest"):
        api.certify(bad, _hash(bad))
    obj["body"]["program"]["latency"] = 1
    bad = _wire(obj)
    with pytest.raises(api.ports.Rejection, match="digest"):
        api.certify(bad, _hash(bad))
    fake = json.loads(report)
    fake["body"]["instrument"]["axes"][0]["phase"] ^= 2
    with pytest.raises(api.ports.Rejection, match="inspection_mismatch"):
        api.inspect(RAW, PIN, _seal(fake))
