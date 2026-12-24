"""Signed Steane port checks, independent amplitudes and hostile wire records."""

from collections import defaultdict
from hashlib import sha256
from importlib import import_module, metadata
import json
from math import sqrt
from pathlib import Path
import subprocess
import sys

import pytest

from qeclang.analysis.frame_io import import_logical_frame
from qeclang.codes import SparseCSSCode
from qeclang.constructions import steane

ROOT = Path(__file__).resolve().parents[1]


def _wire(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()


def _hash(raw):
    return sha256(raw).hexdigest()


def _seal(obj):
    body = dict(schema=obj["schema"], body=obj["body"])
    return _wire({**body, "sha256": _hash(_wire(body))})


@pytest.fixture(scope="module")
def api():
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        yield import_module("port_checks.reader")
    finally:
        sys.path.pop(0)


@pytest.fixture(scope="module")
def raw(api):
    return import_module("port_checks.candidate").produce()


@pytest.fixture(scope="module")
def report(api, raw):
    return api.certify(raw, _hash(raw))


def test_logical_frame_and_signed_action(raw, report):
    source = json.loads(raw)["body"]
    frame = import_logical_frame(SparseCSSCode.from_packed(steane()), source["frame"])
    assert frame.k == 1 and frame.n == 7
    assert frame.x_logicals.rows == frame.z_logicals.rows == ((0, 5, 6),)
    verdict = json.loads(report)["body"]
    assert verdict["candidate"] == _hash(raw)
    assert verdict["frame_sha256"] == _hash(_wire(source["frame"]))
    assert verdict["gate_visits"] == 139
    ops = verdict["operations"]
    enc = ops["encode"]
    assert [s["image"]["label"] for s in enc["stabilizer_images"]] == [
        "+XIXIXIX",
        "+IXXIIXX",
        "+IIIXXXX",
        "+ZIZIZIZ",
        "+IZZIIZZ",
        "+IIIZZZZ",
    ]
    assert [r["stabilizers"] for r in enc["logical_images"]] == [[0], [3, 4, 5]]
    assert enc["ports"]["zero_inputs"] == [1, 2, 3, 4, 5, 6]
    assert enc["end"] == 57 and enc["rank"] == 6
    assert ops["S"]["logical_images"][0]["image"]["label"] == "-YIIIIYY"
    expected = {
        "H": ["+Z", "+X"],
        "S": ["+Y", "+Z"],
        "encode": ["+X", "+Z"],
        "CX": ["+XX", "+IX", "+ZI", "+ZZ"],
    }
    for key, op in ops.items():
        assert [r["logical"]["label"] for r in op["logical_images"]] == expected[key]
        assert op["rank"] == op["n"] - op["k"] == len(op["stabilizer_images"])
    seq = verdict["composition"]
    assert [r["logical"]["label"] for r in seq["logical_images"]] == ["+XI", "+IX", "-YX", "+XZ"]
    assert seq["symplectic_rows"] == [[1, 0, 0, 0], [0, 1, 0, 0], [1, 1, 1, 0], [1, 0, 0, 1]]
    assert [stage["end"] for stage in seq["stages"]] == [114, 121, 128, 142, 149]
    assert [p["sites"] for p in seq["stages"][0]["ports"]["inputs"]] == [[0], [7]]
    for j, (a, b) in enumerate(zip(seq["stages"], seq["stages"][1:])):
        assert a["end"] == b["start"] and b["depends_on"] == [j]
        assert a["ports"]["outputs"] == b["ports"]["inputs"]


def _run(state, gates):
    """Unrelated computational-basis amplitude oracle, no Pauli conjugation."""
    for gate, i, *other in gates:
        out = defaultdict(complex)
        bit = 1 << i
        for w, v in state.items():
            if gate == "H":
                out[w & ~bit] += v / sqrt(2)
                out[w | bit] += (-v if w & bit else v) / sqrt(2)
            elif gate == "CX":
                out[w ^ (1 << other[0]) if w & bit else w] += v
            else:
                out[w] += v * ({"S": 1j, "S_DAG": -1j}[gate] if w & bit else 1)
        state = {w: v for w, v in out.items() if abs(v) > 1e-12}
    return state


def _basis(value):
    # The eight words of the classical simplex code and its odd translate.
    return [v ^ (97 if value else 0) for v in (0, 30, 45, 51, 75, 85, 102, 120)]


def _pair(a, b):
    return {x | (y << 7): 1 / 8 for x in _basis(a) for y in _basis(b)}


def test_state_vector_oracle(raw):
    ops = {k: v["gates"] for k, v in json.loads(raw)["body"]["operations"].items()}
    for a in (0, 1):
        word = {x: 1 / sqrt(8) for x in _basis(a)}
        assert _run({a: 1}, ops["encode"]) == pytest.approx(word)
        assert _run(word, ops["S"]) == pytest.approx({x: 1j**a / sqrt(8) for x in word})
        assert _run(word, ops["H"]) == pytest.approx(
            {x: (-1) ** (a * i) / 4 for i in (0, 1) for x in _basis(i)}
        )
    pair = ops["encode"] + [[gate, *(q + 7 for q in sites)] for gate, *sites in ops["encode"]]
    sequence = pair + ops["H"] + ops["S"] + ops["CX"] + ops["H"]
    for a in (0, 1):
        for b in (0, 1):
            assert _run(_pair(a, b), ops["CX"]) == pytest.approx(_pair(a, b ^ a))
            # Path t through the first H flips the other bit and gains i^t.
            expected = {
                word: v * (1j**t) * (-1) ** ((a + j) * t) / 2
                for t in (0, 1)
                for j in (0, 1)
                for word, v in _pair(j, b ^ t).items()
            }
            assert _run({a | (b << 7): 1}, sequence) == pytest.approx(expected)


def _tables(obj):
    return obj["body"]["operations"]


def _rehash(obj):
    for op in _tables(obj).values():
        op["gate_sha256"] = _hash(_wire(op["gates"]))
    return _seal(obj)


@pytest.mark.parametrize(
    "fault,reason",
    [
        ("missing", "outside_normalizer"),
        ("logical_z", "logical_sign"),
        ("negative", "stabilizer_sign"),
        ("phase", "logical_sign"),
        ("reverse", "logical_action"),
        ("omit_h", "outside_normalizer"),
        ("change_basis", "logical_action"),
        ("wrong_input", "ports"),
        ("permutation", "ports"),
        ("dirty", "ports"),
        ("extra", "ports"),
        ("release", "ports"),
        ("frame", "frame_order"),
        ("rank", "frame"),
        ("code", "code"),
        ("unknown", "body"),
        ("origin", "origin"),
        ("sequence", "sequence"),
        ("ancilla", "site"),
        ("boolean", "site"),
        ("self", "duplicate_site"),
        ("wide", "table_limit"),
    ],
)
def test_resealed_candidate(api, raw, fault, reason):
    obj = json.loads(raw)
    b = obj["body"]
    tables = _tables(obj)
    enc = tables["encode"]
    if fault == "missing":
        enc["gates"].pop()
    elif fault == "logical_z":
        # This wrong encoder still prepares the right logical zero.
        enc["gates"][:0] = [["S", 0], ["S", 0]]
    elif fault == "negative":
        enc["gates"][:0] = [["H", 1], ["S", 1], ["S", 1], ["H", 1]]
    elif fault == "phase":
        tables["S"]["gates"] = [["S", q] for q in range(7)]
    elif fault == "reverse":
        tables["CX"]["gates"] = [["CX", q + 7, q] for q in range(7)]
    elif fault == "omit_h":
        tables["H"]["gates"].pop()
    elif fault == "change_basis":
        enc["gates"].insert(0, ["H", 0])
    elif fault == "wrong_input":
        enc["ports"]["inputs"][0]["sites"] = [1]
    elif fault == "permutation":
        tables["CX"]["ports"]["outputs"].reverse()
    elif fault == "dirty":
        enc["ports"]["zero_inputs"].pop()
    elif fault == "extra":
        enc["ports"]["outputs"][0]["sites"].append(7)
    elif fault == "release":
        tables["S"]["ports"]["released"] = [6]
    elif fault in ("frame", "rank"):
        old = _hash(_wire(b["frame"]))
        if fault == "frame":
            b["frame"]["x_logicals"] = [[0, 1, 2]]
        else:
            b["frame"]["rank_x"]["v"]["rows"][0] = "0x0"
        obj = json.loads(_wire(obj).replace(old.encode(), _hash(_wire(b["frame"])).encode()))
    elif fault == "code":
        b["code"]["hz"].reverse()
    elif fault == "unknown":
        b["checked"] = True
    elif fault == "origin":
        b["reported"]["qldpc"] = "0.5.1"
    elif fault == "sequence":
        b["sequence"].pop()
    elif fault == "ancilla":
        enc["gates"].append(["H", 7])
    elif fault == "boolean":
        enc["gates"].append(["H", False])
    elif fault == "self":
        enc["gates"].append(["CX", 1, 1])
    else:
        enc["gates"] = [["H", 1]] * 129
    other = _rehash(obj)
    with pytest.raises(api.Rejection, match=reason):
        api.certify(other, _hash(other))


@pytest.mark.parametrize("gate", ["M", "R", "T", "IF", "DEPOLARIZE1", "CX_REC", "SWAP"])
def test_unsupported(api, raw, gate):
    obj = json.loads(raw)
    _tables(obj)["encode"]["gates"].append([gate, 0])
    bad = _rehash(obj)
    with pytest.raises(api.Rejection, match="nonunitary_or_unknown") as exc:
        api.certify(bad, _hash(bad))
    assert exc.value.status == "unsupported"


@pytest.mark.parametrize("time", [0, 8, 9, 10, 11, 64, 65, -1, True, 10.0])
def test_feedback(api, raw, time):
    obj = json.loads(raw)
    obj["body"]["feedback"]["events"][-1][3:5] = [time, time]
    data = _seal(obj)
    if type(time) is int and 10 <= time <= 64:
        result = json.loads(api.certify(data, _hash(data)))["body"]["feedback"]
        assert result["use"] == time and result["end"] == 8 and result["available"] == 10
    else:
        why = "early_feedback" if type(time) is int and 0 <= time <= 9 else "time"
        with pytest.raises(api.Rejection, match=why):
            api.certify(data, _hash(data))


@pytest.mark.parametrize(
    "fault,why",
    [
        ("cycle", "dependency"),
        ("self", "dependency"),
        ("repeated", "timing_port"),
        ("gap", "timing_order"),
        ("missing", "feedback"),
        ("latency", "latency"),
        ("duration", "duration"),
        ("drop", "timing_count"),
        ("wrong_cell", "timing_port"),
    ],
)
def test_dependencies(api, raw, fault, why):
    obj = json.loads(raw)
    spec = obj["body"]["feedback"]
    events = spec["events"]
    if fault == "cycle":
        events[0][-1] = ["consume"]
    elif fault == "self":
        events[-1][-1] = ["consume"]
    elif fault == "repeated":
        events[2][0] = "first"
    elif fault == "gap":
        events[2][3:5] = [2, 4]
    elif fault == "missing":
        del spec["latency"]
    elif fault == "latency":
        spec["latency"] = 1
    elif fault == "duration":
        events[3][4] = 7
    elif fault == "drop":
        events.pop()
    else:
        events[-1][2] = [1]
    data = _seal(obj)
    with pytest.raises(api.Rejection, match=why):
        api.certify(data, _hash(data))


@pytest.mark.parametrize(
    "fault", ["sign", "image", "symplectic", "witness", "closure", "clock", "feedback", "status"]
)
def test_inspection_is_not_authority(api, raw, report, fault):
    obj = json.loads(report)
    b = obj["body"]
    seq = b["composition"]
    if fault == "sign":
        seq["logical_images"][2]["logical"]["label"] = "+YX"
    elif fault == "image":
        b["operations"]["S"]["stabilizer_images"][0]["image"]["phase"] = 2
    elif fault == "symplectic":
        seq["symplectic_rows"][0][1] ^= 1
    elif fault == "witness":
        b["operations"]["encode"]["logical_images"][0]["stabilizers"] = []
    elif fault == "closure":
        seq["stages"][3]["ports"]["inputs"][0]["sites"].reverse()
    elif fault == "clock":
        seq["stages"][4]["start"] -= 1
    elif fault == "feedback":
        b["feedback"]["available"] = 8
    else:
        b["status"] = "timeout"
    with pytest.raises(api.Rejection, match="inspection_mismatch"):
        api.inspect(raw, _hash(raw), _seal(obj))


def test_admission(api, raw, report):
    pin = _hash(raw)
    assert api.certify(raw, pin, max_gates=139) == report
    for limit in (138, 0):
        with pytest.raises(api.Rejection, match="gate_budget") as e:
            api.certify(raw, pin, max_gates=limit)
        assert e.value.status == "budget_exhausted"
    for limit in (True, 1025, -1):
        with pytest.raises(api.Rejection, match="limit"):
            api.certify(raw, pin, max_gates=limit)
    with pytest.raises(api.Rejection, match="binding"):
        api.certify(raw, "f" * 64)
    with pytest.raises(api.Rejection, match="immutable_input"):
        api.certify(bytearray(raw), pin)
    obj = json.loads(raw)
    _tables(obj)["encode"]["gates"].reverse()
    stale = _seal(obj)
    with pytest.raises(api.Rejection, match="gate_digest"):
        api.certify(stale, _hash(stale))
    with pytest.raises(api.Rejection, match="digest"):
        api.certify(_wire(obj), _hash(_wire(obj)))
    obj["schema"] = "qeclang.logical_ports.v2"
    bad = _seal(obj)
    with pytest.raises(api.Rejection, match="schema"):
        api.certify(bad, _hash(bad))
    for bad in (
        b'{"x":1,"x":1}',
        b'{"x":NaN}',
        raw[:-1],
        raw + b" ",
        b"[" * 21 + b"]" * 21,
        b" " * 100001,
    ):
        with pytest.raises(api.Rejection, match="invalid_json|noncanonical|json_limit"):
            api.certify(bad, _hash(bad))
    with pytest.raises(api.Rejection, match="json_limit"):
        api.inspect(raw, pin, b" " * 500001)


def _cli(*args, sites=False):
    options = [] if sites else ["-S"]
    return subprocess.run(
        [sys.executable, "-I", "-B", *options, ROOT / "scripts/logical_ports.py", *args],
        capture_output=True,
        check=False,
        timeout=120,
    )


def test_offline_delivery(raw, report, tmp_path):
    path = tmp_path / "private-label"
    path.write_bytes(raw)
    proof = tmp_path / "proof"
    proof.write_bytes(report)
    exported = _cli("export")
    assert exported.returncode == 0 and exported.stdout == raw
    args = ["--digest", _hash(raw)]
    checked = _cli("check", path, *args)
    assert checked.returncode == 0 and checked.stdout == report
    readback = _cli("inspect", path, proof, *args)
    assert readback.returncode == 0 and json.loads(readback.stdout)["inspection"] == _hash(report)
    for failed, why in [
        (_cli("export", "--external"), "dependency_missing"),
        (_cli("check", path, *args, "--max-gates", "138"), "budget_exhausted"),
        (_cli("check", path, "--digest", "0" * 64), "malformed"),
        (_cli("check", tmp_path / "missing-private-label", *args), "input_io"),
    ]:
        assert failed.returncode == 1 and not failed.stdout
        assert json.loads(failed.stderr)["status"] == why
        assert len(failed.stderr) < 160 and b"private-label" not in failed.stderr


def test_reader_without_action_or_producer(raw, tmp_path):
    guard = """
import runpy
import sys

class Block:
    def find_spec(self, name, *args):
        for module in ("port_checks.action", "port_checks.candidate", "qldpc", "stim", "numpy"):
            if name == module or name.startswith(module + "."):
                raise SystemExit("unexpected import: " + name)

def offline(event, args):
    if event.startswith("socket."):
        raise SystemExit("unexpected network access")

sys.meta_path.insert(0, Block())
sys.addaudithook(offline)
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
"""
    candidate = tmp_path / "candidate.json"
    proof = tmp_path / "inspection.json"

    def isolated(command, *args):
        return subprocess.run(
            [
                sys.executable,
                "-IBS",
                "-c",
                guard,
                ROOT / "scripts/logical_ports.py",
                command,
                candidate,
                *args,
                "--digest",
                _hash(candidate.read_bytes()),
            ],
            capture_output=True,
            timeout=10,
        )

    candidate.write_bytes(raw)
    pin = "dad9cfe9746b9ca470055a67b8e3149373b6a6d9f87a83035e79714be9ee8e6b"
    inspection = "57485eecf9edc0a07b05d8a68ba7eb215402f3592d6498d0a416635525df7fee"
    assert _hash(raw) == pin
    checked = isolated("check")
    assert checked.returncode == 0 and not checked.stderr
    assert len(checked.stdout) == 15215 and _hash(checked.stdout) == inspection
    proof.write_bytes(checked.stdout)
    result = isolated("inspect", proof)
    assert result.returncode == 0 and not result.stderr
    assert json.loads(result.stdout) == dict(status="checked", candidate=pin, inspection=inspection)

    obj = json.loads(raw)
    _tables(obj)["encode"]["gates"][:0] = [["S", 0], ["S", 0]]
    candidate.write_bytes(_rehash(obj))
    rejected = isolated("check")
    assert rejected.returncode == 1 and not rejected.stdout
    assert json.loads(rejected.stderr) == dict(status="invalid_candidate", violation="logical_sign")


def test_optional_qldpc_export(raw):
    for name, version in [("qldpc", "0.5.0"), ("stim", "1.16.0")]:
        try:
            installed = metadata.version(name)
        except metadata.PackageNotFoundError:
            pytest.skip("external producer unavailable")
        if installed != version:
            pytest.skip("external producer version not locked")
    actual = _cli("export", "--external", sites=True)
    assert actual.returncode == 0 and actual.stdout == raw


def test_no_zero_only_promotion(api, raw):
    source = json.loads(raw)
    gates = _tables(source)["encode"]["gates"]
    before = _run({0: 1}, gates)
    positive = _run({0: 1, 1: 1}, gates)
    gates[:0] = [["S", 0], ["S", 0]]
    assert _run({0: 1}, gates) == before
    assert _run({0: 1, 1: 1}, gates) != positive
    wrong = _rehash(source)
    with pytest.raises(api.Rejection, match="logical_sign"):
        api.certify(wrong, _hash(wrong))


def test_equivalent_change_needs_its_own_pin(api, raw):
    source = json.loads(raw)
    _tables(source)["H"]["gates"].extend([["H", 4], ["H", 4]])
    other = _rehash(source)
    with pytest.raises(api.Rejection, match="binding"):
        api.certify(other, _hash(raw))
    b = json.loads(api.certify(other, _hash(other)))["body"]
    assert b["operations"]["H"]["end"] == 9 and b["composition"]["end"] == 153
    assert b["gate_visits"] == 145


def test_independent_stim_images(raw, report):
    stim = pytest.importorskip("stim")
    ops = {k: v["gates"] for k, v in _tables(json.loads(raw)).items()}
    result = json.loads(report)["body"]
    enc = ops["encode"]
    ops["sequence"] = (
        enc
        + [[g, *(q + 7 for q in sites)] for g, *sites in enc]
        + ops["H"]
        + ops["S"]
        + ops["CX"]
        + ops["H"]
    )
    for name, gates in ops.items():
        circuit = stim.Circuit()
        for gate, *sites in gates:
            circuit.append(gate, sites)
        proof = result["composition"] if name == "sequence" else result["operations"][name]
        for row in proof["stabilizer_images"] + proof["logical_images"]:
            before = stim.PauliString(row["input"]["label"])
            assert before.after(circuit) == stim.PauliString(row["image"]["label"])
