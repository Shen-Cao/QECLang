"""Logical-space oracle, physical counterexamples and isolated wire-level checks."""

from collections import Counter
from fractions import Fraction
from hashlib import sha256
from importlib import import_module
from itertools import product
import json
import os
from operator import setitem
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/four_site_measurement.py"
RAW = (ROOT / "examples/logical/css_4_2_2_xx.json").read_bytes()
PIN = "1f84d6c6c38fb3e0837ebfc81356380759df816bc73622198de2f512fadc8431"
PROOF = "5f4eb890f21c87bbd43885c9a8ed8910c550c81d383eedd480eba1ed6642c2bb"
WORDS = ["".join(w) for w in product("IXYZ", repeat=3)]


def wire(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()


def digest(raw):
    return sha256(raw).hexdigest()


@pytest.fixture(scope="module")
def api():
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        yield import_module("four_site_checks.reader")
    finally:
        sys.path.pop(0)


@pytest.fixture(scope="module")
def proof(api):
    return api.certify(RAW, PIN, max_work=38010880)


def _logical(name, s):
    # Explicit 16-component logical ket. Use abcd from high bit to low bit.
    # Build the two integer columns of the projector by flipping a and c.
    ket = []
    for letters in product("01", repeat=4):
        if any(c in "01" and c != d for c, d in zip(name, letters)):
            ket.append((0, 0))
            continue
        phase = sum(c == "i" and d == "1" for c, d in zip(name, letters))
        phase += 2 * ("1" in letters[:2])
        ket.append(((1, 0), (0, 1), (-1, 0), (0, -1))[phase % 4])
    sign = (-1) ** s
    state = [tuple(u + sign * v for u, v in zip(ket[x], ket[x ^ 10])) for x in range(16)]
    norm = sum(a * a + b * b for a, b in state)
    p = Fraction(norm, 4 * sum(a * a + b * b for a, b in ket))
    result = dict(s=s, probability=[p.numerator, p.denominator], before=None, after=None)
    if not norm:
        return result
    for stage, t in (("before", sign), ("after", 1)):
        if stage == "after":
            state = [(sign * a, sign * b) if x & 2 else (a, b) for x, (a, b) in enumerate(state)]
        values = [t]
        # Direct matrix elements on abcd. XR=Xa, ZR=ZaZc, YR=YaZc.
        for r, b, d in WORDS:
            op = r + b + ("Z" if r in "YZ" else "I") + d
            flip = int("".join("1" if k in "XY" else "0" for k in op), 2)
            z = int("".join("1" if k in "YZ" else "0" for k in op), 2)
            total = 0
            for x, (a, h) in enumerate(state):
                u, v = state[x ^ flip]
                real, imag = a * u + h * v, h * u - a * v
                total += (-1) ** ((x & z).bit_count()) * (real, -imag, -real, imag)[
                    op.count("Y") % 4
                ]
            assert total in (0, norm, -norm)
            values.append(total // norm)
        result[stage] = values
    return result


def test_all_logical_inputs(proof):
    assert digest(RAW) == PIN and digest(proof) == PROOF
    body = json.loads(proof)["body"]
    truth = body["truth"]
    expected = []
    for name in map("".join, product("01+i", repeat=4)):
        expected.append(dict(input=name, branches=[_logical(name, s) for s in (0, 1)]))
    assert truth == expected == json.loads(RAW)["body"]["truth"]
    leaves = [b for r in truth for b in r["branches"]]
    assert Counter(tuple(b["probability"]) for b in leaves) == {(1, 2): 496, (0, 1): 8, (1, 1): 8}
    assert Counter(x for b in leaves if b["before"] for k in ("before", "after") for x in b[k]) == {
        0: 56448,
        1: 5364,
        -1: 3708,
    }
    assert body["checks"]["nonzero"] == 504 and body["work"] == 38010880
    inst = body["instrument"]
    assert inst["meter_pullback"] == "+XIIXXIIXZ" and inst["ranks"] == [4, 5, 11]
    assert inst["logical_counts"] == [4, 3] and inst["axes"][0]["Y"] == "+XZIYIZIZ"
    assert [b["ready"] for b in inst["corrections"]] == [41, 45]
    assert [r[2] for r in body["program"]["events"]] == [11, 22, 26, 27, 35, 36, 39]
    assert body["action"]["phase_images"][4]["label"] == "+YIIYIIII"


def test_poles_and_correlations(proof):
    table = {r["input"]: r["branches"] for r in json.loads(proof)["body"]["truth"]}
    poles = {"0": "Z", "1": "-Z", "+": "X", "-": "-X", "i": "Y", "j": "-Y"}
    cases = {
        "+0+0": (None, "-00"),
        "+1+0": ("+10", None),
        "i000": ("j00",) * 2,
        "i010": ("i00",) * 2,
        "00i0": ("i00", "j00"),
        "000i": ("00i",) * 2,
        "+++0": ("+10", "-00"),
    }
    for a, b, c, d in product("01", repeat=4):
        cases[a + b + c + d] = (str(int(a != c)) + b + d,) * 2
    for name, outputs in cases.items():
        for branch, out in zip(table[name], outputs, strict=True):
            if not out:
                assert branch["before"] is branch["after"] is None
                continue
            for index, k in enumerate(out):
                word = "I" * index + poles[k][-1] + "I" * (2 - index)
                assert branch["after"][1 + WORDS.index(word)] == (-1 if "-" in poles[k] else 1)
    for name in ("++00", "i+i+"):
        for s, b in enumerate(table[name]):
            t = (-1) ** s
            rb = (
                {"II": 1, "XZ": -1, "ZX": -1, "YY": 1}
                if name == "++00"
                else {"II": 1, "ZZ": t, "XY": -1, "YX": -t}
            )
            for word, value in zip(WORDS, b["after"][1:], strict=True):
                assert value == rb.get(word[:2], 0) * (
                    word[2] in ("IZ" if name == "++00" else "IX")
                )


def test_physical_counterexamples(api):
    m = api.branches
    error = import_module("static_checks.contract").Rejection
    p = json.loads(RAW)["body"]["program"]
    a, b, w, h, c, k, _ = [e[4] for e in p["events"]]
    code = api.build_reference("css_4_2_2")
    frame = api.import_logical_frame(
        api.SparseCSSCode.from_packed(code), json.loads(RAW)["body"]["source"]["frame"]
    )
    st, logic = m._basis(code, frame)
    for enc, offset in ((a, 0), (b, 4)):
        for j, pair in enumerate(({0, 15}, {5, 10}, {6, 9}, {3, 12})):
            bare = ((j >> 1) + 2 * (j & 1)) << offset
            assert m.amp._apply({bare: (1, 0)}, enc) == {x << offset: (1, 0) for x in pair}
    x = m.Pauli(1, 0)
    assert m._label(m.ports._push(x, m._inverse(w))) == "-YIIIIIII"
    assert m._label(m.ports._push(x, w)) == "+YIIIIIII"
    with pytest.raises(error, match="phase_action"):
        m._action(st, logic, a + b, w + [["S", q] for q in (0, 0, 1, 1)])
    for gates in (c[1:], [["CX", 0, 8], *c[1:]]):
        with pytest.raises(error, match="meter_projection"):
            m._amplitudes("0000", a + b + w, h + gates + k)
    assert m._amplitudes("+0+0", a + b + w, h + c + k) == m._amplitudes(
        "+0+0", a + b + w, h + c[::-1] + k
    )
    parity = logic[0] * logic[2]
    wrong = dict(p["branches"][1], gates=[["S", q] for q in (1, 1, 3, 3)])
    with pytest.raises(error, match="remaining_sign"):
        m._correction(wrong, st, parity, [logic[0]], logic[6])
    axes, _ = m._axes(st, logic, parity)
    assert m._label(axes[0][1]) == "+XZIYIZIZ"
    panel = [r * b * d for r, b, d in product(*[(m.Pauli(0, 0), *t) for t in axes])]
    values = _logical("++00", 0)["before"][1:]
    values[WORDS.index("YYI")] *= -1
    with pytest.raises(error, match="state_sign"):
        m._pure(st + [parity], panel, values)


GUARD = r"""
import json,os,sys,runpy,signal
blocked=[]
calls={}
root,log,mode=sys.argv[1:4]
del sys.argv[:4]
def deny(value):
    blocked.append(value)
    raise RuntimeError
def audit(event,args):
    if event.startswith(("socket.","subprocess.","os.spawn","os.exec","os.system")):
        deny(event)
    if event=="open" and isinstance(args[0],str) and args[0].startswith(root+"/"):
        local=args[0][len(root)+1:]
        if local.startswith(("tests/","examples/")) and not (sys.argv[1]=="export" and local=="examples/logical/css_4_2_2_xx.json"):
            deny(local)
sys.addaudithook(audit)
def platform(name):
    return name.split(".")[0] in ("static_memory","static_checks","memory_checks","rate_optimum") or name=="qeclang.circuits.stim_backend"
class Barrier:
    def find_spec(self,name,*args):
        if (platform(name) or name.split(".")[0] in "ssip tqec qldpc stim numpy scipy numba galois qiskit magic_checks".split()
            or name.split(".")[-1] in "producer candidate action extract_ssip".split()
            or name in ("measurement_checks.reader","measurement_checks.merge")):
            deny(name)
sys.meta_path.insert(0,Barrier())
watched=set("build_reference import_logical_frame rank __post_init__ _replay _push _apply _turn _norm _moment _project _pure _amplitudes _coordinates _product substitute _describe produce certify _stim".split())
def trace(f,event,arg):
    if event=="call" and (name:=f.f_code.co_name) in watched:
        group=f.f_globals.get("__name__","")
        if name=="__post_init__" and group not in ("qeclang.codes.pauli","qeclang.algebra.binary"):
            return
        key=group+"."+name
        if key=="four_site_checks.reader.certify": return
        if name in ("produce","_stim") or key=="port_checks.reader.certify":
            deny(key)
        calls[key]=calls.get(key,0)+1
        if key=="port_checks.reader._push":
            gates=f.f_locals["gates"]
            caller=f.f_back
            if caller.f_code.co_name=="<listcomp>":  # Before Python 3.12
                caller=caller.f_back
            # Store each distinct gate sequence once, retaining every call in order.
            tables=calls.setdefault("gate_tables",[])
            if gates not in tables:
                tables.append([list(gate) for gate in gates])
            calls.setdefault("pushes",[]).append((caller.f_code.co_name,tables.index(gates)))
def interrupt(sig,frame):
    if not mode.startswith("short"):
        raise TimeoutError("private alarm")
writes=0
def io_trace(f,event,arg):
    global writes
    if event=="c_call" and arg is os.write and f.f_locals.get("fd")==1:
        writes+=1
        if writes==1:
            signal.setitimer(signal.ITIMER_REAL,0.15)
        elif writes==2 and mode.startswith("short"):
            os.write(int(mode[5:]),b"!")
if mode:
    signal.signal(signal.SIGALRM,interrupt)
    sys.setprofile(io_trace)
else:
    sys.setprofile(trace)
try:
    runpy.run_path(sys.argv[0],run_name="__main__")
finally:
    sys.setprofile(None)
    signal.setitimer(signal.ITIMER_REAL,0)
    blocked.extend(n for n in sys.modules if platform(n))
    required=["evidence_runtime","evidence_wire"]
    shared=[n for n in required if n in sys.modules and sys.modules[n].__file__==root+"/scripts/"+n+".py"]
    with open(log,"w") as f:
        json.dump(dict(blocked=blocked,calls=calls,shared=shared,writes=writes),f)
    assert not blocked and shared==required,(blocked,shared)
"""


def cli(path, *args, mode="", stdout=subprocess.PIPE, **kwargs):
    cmd = [sys.executable, "-IBS", "-c", GUARD, ROOT, path / "trace.json", mode, SCRIPT, *args]
    proc = subprocess.run(
        cmd, cwd=path, stdout=stdout, stderr=subprocess.PIPE, timeout=20, **kwargs
    )
    data = json.loads((path / "trace.json").read_bytes())
    assert not data["blocked"] and data["shared"] == ["evidence_runtime", "evidence_wire"]
    with (path / "runs.jsonl").open("ab") as log:
        log.write(
            wire(
                dict(
                    op=args[0],
                    mode=mode,
                    trace=data,
                    rc=proc.returncode,
                    error=proc.stderr.decode(),
                )
            )
            + b"\n"
        )
    return proc, data["calls"]


def stages(calls, full):
    if not full:
        assert not calls
        return
    assert calls["four_site_checks.branches._amplitudes"] == 256
    assert calls["four_site_checks.branches._pure"] == 1008
    assert calls["four_site_checks.branches._project"] >= 256
    assert calls["measurement_checks.amplitudes._moment"] == 1008 * 69
    events = json.loads(RAW)["body"]["program"]["events"]
    encoder = events[0][4] + events[1][4]
    forward = encoder + [["S", q] for q in range(4)]
    inverse = [["S_DAG", q] for q in reversed(range(4))] + encoder[::-1]
    tables = calls["gate_tables"]
    pushes = [(caller, tables[i]) for caller, i in calls["pushes"]]
    assert Counter(len(gates) for _, gates in pushes) == {0: 69, 4: 81, 6: 1, 12: 12, 16: 142}
    walks = [(caller, gates) for caller, gates in pushes if len(gates) == 16]
    # The meter pullback and all 129 truth pullbacks must independently use S†.
    expected = [("_action", forward)] * 12 + [("replay", inverse)] + [("_truth", inverse)] * 129
    assert walks == expected
    assert calls["qeclang.catalog.references.build_reference"] == 1
    assert calls["qeclang.analysis.frame_io.import_logical_frame"] == 1
    for k in ("_push", "_product", "_coordinates", "substitute", "_describe"):
        assert calls["port_checks.reader." + k] > 0


def reject(proc, status, reason):
    assert proc.returncode == 1 and proc.stdout == b"" and len(proc.stderr) <= 160
    assert json.loads(proc.stderr) == dict(status=status, violation=reason)


def test_isolation(tmp_path, proof):
    p, calls = cli(tmp_path, "export")
    assert p.returncode == 0 and p.stdout == RAW and not p.stderr
    stages(calls, False)
    for op, out in (
        ("check", proof),
        ("inspect", wire(dict(status="checked", candidate=PIN, inspection=PROOF))),
    ):
        args = files(tmp_path, op, proof)
        p, calls = cli(tmp_path, *args, "--max-work", "00038010880")
        stages(calls, True)
        assert p.returncode == 0 and p.stdout == out and not p.stderr
        for limit in ("0", "38010879"):
            p, calls = cli(tmp_path, *args, "--max-work", limit)
            stages(calls, False)
            reject(p, "budget_exhausted", "work")


def files(path, op, proof):
    c, i = path / "candidate", path / "inspection"
    c.write_bytes(RAW)
    i.write_bytes(proof)
    return [op] if op == "export" else [op, c, *([i] if op == "inspect" else []), "--digest", PIN]


def _flip(label):
    return "-" + label[1:]


def _faults(b):
    """Each test makes *one* requested mutation on a fresh decoded envelope."""
    src, p, truth = b["source"], b["program"], b["truth"]
    f = src["frame"]
    g = [r[-1] for r in p["events"]]
    odd = p["branches"][1]

    def val(r):
        return truth[r]["branches"][0]

    # Tuples describe linked changes as a single counterexample.
    return [
        ("code", lambda: setitem(src["code"]["hx"][0], slice(2), [1, 0])),
        ("code", lambda: src["code"].update(name="different")),
        ("frame", lambda: (f["x_logicals"].reverse(), f["z_logicals"].reverse())),
        ("frame", lambda: setitem(f["x_logicals"], 0, [1, 2])),
        ("frame", lambda: f["rank_x"]["v"].update(rows=["0xe"])),
        ("inputs", lambda: p.update(inputs=[1, 0, 4, 5])),
        ("zero", lambda: p["zero"].pop()),
        ("outputs", lambda: setitem(p["outputs"], -1, 8)),
        ("gate_count", lambda: g[0].pop()),
        ("gate_order", lambda: setitem(g[0], 0, ["CX", 3, 0])),
        ("gate_count", lambda: g[2].pop()),
        ("gate_order", lambda: setitem(g[2], 0, ["H", 0])),
        ("gate_count", lambda: g[3].clear()),
        ("gate_order", lambda: setitem(g[4], 0, ["CX", 0, 8])),
        (
            "gate_order",
            lambda: (
                p.update(parity="+IXXIXIIX"),
                setitem(g[4], slice(2), [["CX", 8, 1], ["CX", 8, 2]]),
            ),
        ),
        ("gate_order", lambda: setitem(g[4], slice(2), g[4][1::-1])),
        ("parity", lambda: p.update(parity="+XXXXIIII")),
        ("gate_count", lambda: g[6].clear()),
        ("gate_order", lambda: setitem(g[6][0], 1, 0)),
        ("gate_order", lambda: setitem(odd["gates"][0], 1, 8)),
        ("feedback", lambda: p.update(cell="m")),
        ("branch", lambda: (p["branches"][0].update(s=1), odd.update(s=0))),
        ("branch", lambda: (p["branches"][0].update(eigenvalue=-1), odd.update(eigenvalue=1))),
        (
            "gate_order",
            lambda: odd.update(frame="+IZIZIIII", gates=[["S", q] for q in (1, 1, 3, 3)]),
        ),
        ("gate_count", lambda: odd["gates"].pop()),
        ("early_feedback", lambda: odd.update(start=40, end=44)),
        ("dependency", lambda: setitem(p["events"][4], 3, ["couple"])),
        ("axes", lambda: setitem(p["axes"], slice(1, 3), p["axes"][:0:-1])),
        ("axis_sign", lambda: p["axes"][0].update(Y=_flip(p["axes"][0]["Y"]))),
        (
            "truth_table",
            lambda: (
                val(0).update(probability=[1, 3]),
                truth[0]["branches"][1].update(probability=[2, 3]),
            ),
        ),
        ("truth_table", lambda: truth[136]["branches"][1].update(probability=[1, 2])),
        ("truth_table", lambda: flip_words([val(12)], ["YII"])),
        ("truth_table", lambda: flip_words(truth[160]["branches"], ["XZI", "XZZ", "ZXI", "ZXZ"])),
        ("truth_table", lambda: setitem(val(0)["after"], 0, -1)),
        ("truth_table", lambda: flip_words([val(238)], ["XYI", "XYX"])),
        ("empty", lambda: val(136).update(before=[1] * 65, after=[1] * 65)),
        ("rows", lambda: truth.pop()),
    ]


def flip_words(branches, words):
    for b in branches:
        for stage in ("before", "after"):
            for word in words:
                i = 1 + WORDS.index(word)
                assert b[stage][i]
                b[stage][i] *= -1


def _forgeries(b):
    image = b["action"]["phase_images"][0]
    branch = b["truth"][0]["branches"][0]
    return [
        ("inspection", lambda: b.update(future=1)),
        ("moments", lambda: branch["before"].pop()),
        ("probability", lambda: branch.update(probability=[1, 0])),
        ("images", lambda: image.update(x=True)),
        ("instrument", lambda: b["instrument"]["corrections"][0].update(pending=["Z"])),
        ("inspection_mismatch", lambda: b.update(work=1)),
        ("inspection_mismatch", lambda: image.update(label=_flip(image["label"]))),
        ("inspection_mismatch", lambda: b["checks"].update(nonzero=512)),
    ]


def changes(a, b, path=""):
    if type(a) is type(b) is dict:
        for key in sorted(a.keys() ^ b.keys()):
            yield path + "." + key
        for key in sorted(a.keys() & b.keys()):
            yield from changes(a[key], b[key], path + "." + key)
    elif type(a) is type(b) is list and len(a) == len(b):
        for j, (x, y) in enumerate(zip(a, b, strict=True)):
            yield from changes(x, y, path + "." + str(j))
    elif type(a) is not type(b) or a != b:
        yield path


def seal(obj):
    obj["sha256"] = digest(wire(dict(schema=obj["schema"], body=obj["body"])))
    return wire(obj)


@pytest.mark.parametrize("number", range(1, 46))
def test_resealed(tmp_path, proof, number):
    op, old = ("check", RAW) if number <= 37 else ("inspect", proof)
    args = files(tmp_path, op, proof)
    obj = json.loads(old)
    b = obj["body"]
    if op == "check":
        reason, alter = _faults(b)[number - 1]
        alter()
        for field in ("code", "frame"):
            b["source"][field + "_sha256"] = digest(wire(b["source"][field]))
        b["program_sha256"] = digest(wire(b["program"]))
    else:
        reason, alter = _forgeries(b)[number - 38]
        alter()
    bad = seal(obj)
    assert digest(bad) != digest(old)
    if op == "check":
        args[-1] = digest(bad)
    args[1 if op == "check" else 2].write_bytes(bad)
    result, calls = cli(tmp_path, *args)
    malformed = (
        "zero",
        "gate_count",
        "rows",
        "empty",
        "inspection",
        "moments",
        "probability",
        "images",
        "instrument",
    )
    status = "malformed" if reason in malformed else "invalid_candidate"
    record = dict(
        number=number,
        op=op,
        old=digest(old),
        new=digest(bad),
        fields=list(changes(json.loads(old), obj)),
        expected=[status, reason],
        actual=json.loads(result.stderr),
        rc=result.returncode,
        stdout=len(result.stdout),
        stderr=len(result.stderr),
        calls=calls,
    )
    (tmp_path / "attack.json").write_bytes(wire(record))
    reject(result, status, reason)
    stages(calls, reason in ("axis_sign", "truth_table", "inspection_mismatch"))


def test_limits_and_invalid_json(api, proof):
    error = import_module("static_checks.contract").Rejection
    for limit in (-1, 40000001, True):
        with pytest.raises(error, match="limit"):
            api.certify(RAW, PIN, max_work=limit)
    for arg in (bytearray(RAW), memoryview(RAW)):
        with pytest.raises(error, match="immutable_input"):
            api.certify(arg, PIN)
    with pytest.raises(error, match="immutable_input"):
        api.inspect(RAW, PIN, bytearray(proof))
    for raw in (
        RAW + b"\n",
        RAW + b"xxx",
        RAW[:-1],
        b'{"x":1,"x":2}',
        b'{"y":{"x":1,"x":1}}',
        b"NaN",
        b"Infinity",
        b"1e999",
        b"-0",
        b'"\\ud800"',
        b"\xff",
        b"\xef\xbb\xbf" + RAW,
    ):
        with pytest.raises(error) as info:
            api.certify(raw, digest(raw))
        assert info.value.status == "malformed"
    for raw in (
        b"X" * 400001,
        b"[" * 21 + b"]" * 21,
        wire("x" * 257),
        wire(2**32),
        wire([1] * 100000),
    ):
        with pytest.raises(error, match="json_limit") as info:
            api.certify(raw, digest(raw))
        assert info.value.status == "budget_exhausted"
    obj = json.loads(RAW)
    with pytest.raises(error, match="binding"):
        api.certify(RAW, "0" * 64)
    obj["body"]["future"] = 1
    with pytest.raises(error, match="digest"):
        api.certify(wire(obj), digest(wire(obj)))
    for path, value, status in [
        ("truth.1.branches.0.probability", [2, 4], "malformed"),
        ("truth.1.branches.0.probability", [-1, -2], "malformed"),
        ("truth.1.branches.0.s", False, "malformed"),
        ("truth.1.branches.0.before.0", 1.0, "malformed"),
        ("program.events.0.4.0.1", 9, "malformed"),
        ("program.events.0.4.0.0", "T", "unsupported"),
        ("program.available", 65, "malformed"),
        ("source.code.future", True, "malformed"),
        ("source.frame.k", 2.0, "malformed"),
        ("source.code_sha256", "0" * 64, "malformed"),
        ("program.branches.1.start", 42, "invalid_candidate"),
    ]:
        obj = json.loads(RAW)
        b = target = obj["body"]
        *keys, key = path.split(".")
        for k in keys:
            target = target[int(k) if k.isdigit() else k]
        target[int(key) if key.isdigit() else key] = value
        b["program_sha256"] = digest(wire(b["program"]))
        raw = seal(obj)
        with pytest.raises(error) as info:
            api.certify(raw, digest(raw))
        assert info.value.status == status


@pytest.mark.parametrize("op", ["check", "inspect"])
def test_versions(tmp_path, proof, op):
    for schema, status in [(False, "malformed"), ("future", "unsupported")]:
        args = files(tmp_path, op, proof)
        obj = json.loads(RAW if op == "check" else proof)
        obj["schema"] = schema
        raw = seal(obj)
        args[-3].write_bytes(raw)
        if op == "check":
            args[-1] = digest(raw)
        proc, calls = cli(tmp_path, *args)
        reject(proc, status, "schema")
        stages(calls, False)


def test_arguments(tmp_path, proof):
    args = files(tmp_path, "check", proof)
    for value in ("+1", "1_0", " 1", "-0", "1 ", "９", "", "40000001", "3" * 5000):
        proc, calls = cli(tmp_path, *args, "--max-work", value)
        reject(proc, "malformed", "limit")
        stages(calls, False)
    for extra in [("--digest", PIN), ("--max-work", "1", "--max-work", "2"), ("--max-w", "1")]:
        proc, calls = cli(tmp_path, *args, *extra)
        reject(proc, "malformed", "arguments")
        stages(calls, False)
    proc, _ = cli(tmp_path, "check", tmp_path / ("secret" * 1000), "--digest", PIN)
    reject(proc, "input_io", "unreadable")


linux = pytest.mark.skipif(sys.platform != "linux", reason="Linux pipe sizing, limits and signals")


@linux
@pytest.mark.parametrize("op", ["export", "check", "inspect"])
def test_delivery(tmp_path, proof, op):
    import fcntl

    args = files(tmp_path, op, proof)
    expected = {
        "check": proof,
        "export": RAW,
        "inspect": wire(dict(status="checked", candidate=PIN, inspection=PROOF)),
    }[op]
    limit = len(expected) - 1
    command = """import resource,sys,runpy
n=int(sys.argv.pop(1))
resource.setrlimit(resource.RLIMIT_FSIZE,(n,n))
del sys.argv[0]
runpy.run_path(sys.argv[0],run_name="__main__")"""
    with (tmp_path / "short").open("wb") as f:
        proc = subprocess.run(
            [sys.executable, "-IBS", "-c", command, str(limit), SCRIPT, *args],
            timeout=20,
            stdout=f,
            stderr=subprocess.PIPE,
        )
    assert (tmp_path / "short").read_bytes() == expected[:-1]
    assert proc.returncode == 1 and len(proc.stderr) <= 160
    assert json.loads(proc.stderr) == dict(status="output_io", violation="delivery")
    sizes = []
    for partial in [False] if op == "inspect" else [False, True]:
        r, w = os.pipe()
        try:
            cap = fcntl.fcntl(w, fcntl.F_SETPIPE_SZ, 4096)
            initial = b"" if partial else b"." * cap
            assert os.write(w, initial) == len(initial)
            proc, _ = cli(tmp_path, *args, mode="alarm", stdout=w)
            os.set_blocking(r, False)
            data = os.read(r, cap)
            assert data == (expected[:cap] if partial else initial)
            assert proc.returncode == 1 and len(proc.stderr) <= 160
            assert json.loads(proc.stderr) == dict(status="timeout", violation="interrupted")
            sizes.append([cap, len(data) - len(initial)])
        finally:
            os.close(w)
            os.close(r)
    (tmp_path / "delivery.json").write_bytes(wire(dict(op=op, limit=limit, pipes=sizes)))


@linux
def test_short_write_then_drain(tmp_path):
    from contextlib import contextmanager
    import fcntl
    import select
    import time

    @contextmanager
    def pipe():
        r, w = os.pipe()
        with os.fdopen(r, "rb", 0) as reader, os.fdopen(w, "wb", 0) as writer:
            yield reader, writer

    def receive(stream, size):
        left = deadline - time.monotonic()
        assert left > 0 and select.select([stream], [], [], left)[0]
        return stream.read(size)

    # Hold the reader until an alarm interrupts write(2) after a prefix.
    # The next real os.write signals the parent to drain the pipe.
    with pipe() as (notice, notify), pipe() as (source, sink):
        fcntl.fcntl(sink, fcntl.F_SETPIPE_SZ, 4096)
        capacity = fcntl.fcntl(source, fcntl.F_GETPIPE_SZ)
        assert 0 < capacity < len(RAW)
        cmd = [
            sys.executable,
            "-IBS",
            "-c",
            GUARD,
            ROOT,
            tmp_path / "trace.json",
            "short" + str(notify.fileno()),
            SCRIPT,
            "export",
        ]
        with subprocess.Popen(
            cmd, stdout=sink, stderr=subprocess.PIPE, pass_fds=(notify.fileno(),)
        ) as p:
            try:
                sink.close()
                notify.close()
                deadline = time.monotonic() + 10
                assert receive(notice, 1) == b"!"
                out = bytearray()
                while chunk := receive(source, capacity):
                    out.extend(chunk)
                    assert len(out) <= len(RAW)
                _, err = p.communicate(timeout=10)
                assert p.returncode == 0 and not err and out == RAW
            finally:
                if p.poll() is None:
                    p.kill()
    trace = json.loads((tmp_path / "trace.json").read_bytes())
    assert trace["writes"] >= 2 and not trace["blocked"]
    (tmp_path / "pipe.json").write_bytes(wire(dict(capacity=capacity, received=len(out))))


@linux
def test_io_errors_and_external_kill(tmp_path):
    for broken in (True, False):
        r, w = os.pipe()
        try:
            if broken:
                os.close(r)
            else:
                os.set_blocking(w, False)
                with pytest.raises(BlockingIOError):
                    while True:
                        os.write(w, b"." * 4096)
            proc = subprocess.run(
                [sys.executable, "-IBS", SCRIPT, "export"],
                stdout=w,
                stderr=subprocess.PIPE,
                timeout=20,
            )
            assert proc.returncode == 1 and len(proc.stderr) <= 160
            assert json.loads(proc.stderr) == dict(status="output_io", violation="delivery")
        finally:
            os.close(w)
            if not broken:
                os.close(r)
    fifo = tmp_path / "blocked"
    os.mkfifo(fifo)
    args = [SCRIPT, "check", fifo, "--digest", PIN]
    with pytest.raises(subprocess.TimeoutExpired):
        subprocess.run([sys.executable, "-IBS", *args], capture_output=True, timeout=1)
    interrupt = """import runpy,sys,signal
def stop(*_):
    raise TimeoutError
def audit(event,args):
    if event=="open" and args[0]==sys.argv[2]:
        signal.setitimer(signal.ITIMER_REAL,0.1)
del sys.argv[0]
signal.signal(signal.SIGALRM,stop)
sys.addaudithook(audit)
runpy.run_path(sys.argv[0],run_name="__main__")"""
    p = subprocess.run(
        [sys.executable, "-IBS", "-c", interrupt, *args], capture_output=True, timeout=20
    )
    reject(p, "timeout", "interrupted")


def test_torn_and_stale_pins(tmp_path, proof):
    for op, data in [("check", RAW), ("inspect", proof)]:
        args = files(tmp_path, op, proof)
        for bad, status, reason in [
            (data[:-1], "malformed", "invalid_json"),
            (data + b"\n", "malformed", "noncanonical"),
            (b"x" * 500001, "budget_exhausted", "json_limit"),
            (
                data.replace(b'"work":38010880', b'"work":38010881').replace(
                    b'"cell":"s"', b'"cell":"m"'
                ),
                "malformed",
                "digest",
            ),
        ]:
            args[-3].write_bytes(bad)
            p, calls = cli(tmp_path, *args)
            stages(calls, False)
            reject(p, status, reason)
    args = files(tmp_path, "check", proof)
    obj = json.loads(RAW)
    obj["body"]["truth"][0]["input"] = "1111"
    args[1].write_bytes(seal(obj))
    p, calls = cli(tmp_path, *args)
    stages(calls, False)
    reject(p, "malformed", "binding")
