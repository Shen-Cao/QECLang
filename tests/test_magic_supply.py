"""One offline injection, its conditional outcomes and a bounded service ledger."""

from fractions import Fraction as F
from hashlib import sha256
from importlib import import_module
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/magic_supply.py"
EXAMPLE = ROOT / "examples/logical/steane_t_supply.json"
RAW = EXAMPLE.read_bytes()
PIN = "a5b523dfede73182b9885f4a08df5290c8f524ab58826242b1e3fa53880a47c4"
PROOF = "e429184bad8b1aec36ac911330cef98eb2d010c7cfdb67070baa4750e78536d5"


def wire(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()


def seal(obj):
    obj["sha256"] = sha256(wire(dict(schema=obj["schema"], body=obj["body"]))).hexdigest()
    return wire(obj)


@pytest.fixture(scope="module")
def api():
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        yield import_module("magic_checks.reader")
    finally:
        sys.path.pop(0)


@pytest.fixture(scope="module")
def report(api):
    return api.certify(RAW, PIN, max_work=1108288)


def test_source_and_exact_field(api, report):
    assert sha256(RAW).hexdigest() == PIN and sha256(report).hexdigest() == PROOF
    parent = wire(json.loads(RAW)["body"]["parent"])
    assert parent == (EXAMPLE.parent / "steane_zz.json").read_bytes() and parent.count(b"null") == 9
    b = json.loads(report)["body"]
    assert b["frame"]["ready"] == [138, 141] and b["frame"]["rank"] == 13 and b["frame"]["k"] == 1
    assert [a["label"] for a in b["frame"]["axes"]] == [
        "-YIIIIYYXIIIIXX",
        "-XIIIIXXXIIIIXX",
        "+ZIIIIZZIIIIIII",
    ]
    assert (
        b["action"]["gates_sha256"]
        == sha256(wire(json.loads(RAW)["body"]["instrument"]["gates"])).hexdigest()
    )
    alg = api.injection
    v = alg.ONE
    for _ in range(4):
        v = v * alg.OMEGA
    assert v == alg.Scalar(-1) and v * v == alg.ONE
    assert alg.Scalar(1, 2, 3, 4) / alg.Scalar(1, 2, 3, 4) == alg.ONE
    with pytest.raises(ValueError, match="zero_divisor"):
        alg.ONE / alg.ZERO
    assert (alg.Scalar(1, 2, 3, 4) * alg.Scalar(5, 6, 7, 8)).parts() == [
        [-56, -36, 1],
        [102, 60, 1],
    ]
    with pytest.raises(ValueError, match="arithmetic"):
        alg.Scalar(2**256)


def test_branch_oracle(report):
    b = json.loads(report)["body"]
    # Signed poles and eighth roots, independent of the channel code.
    poles = {
        "00": "Z.",
        "01": ".Z",
        "10": ".z",
        "11": "z.",
        "+0": "Zz",
        "+1": "zZ",
        "++": "XX",
        "+-": "xx",
        "-+": "xx",
        "i+": "YY",
        "j+": "yy",
    }

    def xyz(axis, step):
        if axis.upper() == "Z":
            return [[0, 0, 1], [0, 0, 1], [1 if axis == "Z" else -1, 0, 1]]
        k = (2 * "XYxy".index(axis) + step) % 8
        return [[0, 1 if k in (1, 7) else -1, 2], [0, 1 if k in (1, 3) else -1, 2], [0, 0, 1]]

    assert len(b["ideal"]) == 22
    for i, row in enumerate(b["ideal"]):
        name = list(poles)[i // 2]
        s = i % 2
        assert (row["input"], row["s"]) == (name, s)
        a = poles[name][s]
        if a == ".":
            assert row["p_s"] == [0, 1] and row["ready"] is row["after"] is row["outcomes"] is None
            continue
        ps = F(1, 2) if i >= 8 else F(1)
        assert row["ready"] == 138 + 3 * s and F(*row["p_s"]) == ps
        assert row["after"] == [1, *[(int(a == t) - int(a == t.lower())) for t in "XYZ"]]
        assert len(row["outcomes"]) == 2
        for m, r in enumerate(row["outcomes"]):
            assert (
                r["m"] == m and r["conditional"] == [1, 2] and F(*r["joint_given_supply"]) == ps / 2
            )
            assert r["before_xyz"] == xyz(a, 1 - 2 * m) and r["after_xyz"] == xyz(a, 1)
            assert r["phase_gate_count"] == 7 * m
    zero = [[0, 0, 1], [0, 0, 1]]
    v = [[[0, 1, 2], [0, 0, 1]], [[1, 0, 2], [1, 0, 2]], [[0, 0, 1], [0, 1, 2]]]
    for m, r in enumerate(b["action"]["outcomes"]):
        assert r["k"] == [[v[m], zero], [zero, v[1 - m]]]
        assert r["corrected"] == [[v[m], zero], [zero, v[1 + m]]]


def test_physical_without_admission(api, report):
    f = json.loads(report)["body"]["frame"]
    gates = json.loads(RAW)["body"]["instrument"]["gates"]
    gates["cx"].reverse()
    api.injection.physical(f, gates)  # commutes, even though not the frozen order
    gates["cx"][0][1:] = [15, 6]
    with pytest.raises(ValueError, match="controlled_action"):
        api.injection.physical(f, gates)
    gates["cx"].pop(0)
    with pytest.raises(ValueError, match="controlled_action"):
        api.injection.physical(f, gates)
    gates["cx"].append(["CX", 6, 15])
    for g in gates["if_one"]:
        g[0] = "S" if g[0] == "S_DAG" else "S_DAG"
    with pytest.raises(ValueError, match="phase_action"):
        api.injection.physical(f, gates)


@pytest.mark.parametrize(
    "index,p,tau,g,mass,quantiles",
    [
        (0, 3, 6, 148, [57, 3, 4], [164, 168, 171]),
        (1, 2, 6, 148, [44, 4, 16], [164, 171, 171]),
        (2, 3, 8, 148, [54, 6, 4], [166, 172, 175]),
        (3, 3, 6, 152, [30, 30, 4], [164, 170, 171]),
    ],
)
def test_slots(report, index, p, tau, g, mass, quantiles):
    b = json.loads(report)["body"]
    summary = b["summary"][index]
    assert len(b["paths"]) == 40 and len(b["summary"]) == 4
    assert summary["case"] == "BYCG"[index] and summary["ready_quantiles"] == quantiles
    assert [64 * F(*summary[k]) for k in ("on_time", "late", "exhausted")] == mass
    assert summary["meets_target"] is (index == 0)
    assert summary["peaks"] == dict(factory=4, buffer=1, resource=1, data=14)
    q = 1 - F(p, 4)
    avg = summary["expected_costs"]
    u = (
        sum((1 - q) * q**j * max(g - r - (j + 1) * tau, 0) for j in range(2) for r in (138, 141))
        / 2
    )
    assert F(*avg["elapsed_slots"]) == u + tau * (1 + q) + F(29, 2) * (1 - q * q)
    rows = b["paths"][10 * index : 10 * index + 10]
    for i, row in enumerate(rows):
        s, j = divmod(i, 5)
        path = ("S0", "S1", "FS0", "FS1", "FF")[j]
        assert (row["s"], row["case"], row["path"]) == (s, summary["case"], path)
        n = 1 + int(j >= 2)
        start = 138 + 3 * s
        h = start + n * tau
        c = max(g, h)
        ff = j == 4
        e = h if ff else c + 11 + 7 * (j % 2)
        assert row["ready_or_abort"] == e and row["status"] == (
            "exhausted" if ff else "late" if e > 168 else "on_time"
        )
        assert F(*row["mass"]) == (q * q / 2 if ff else q ** (n - 1) * (1 - q) / 4)
        assert row["inventory"] == ([] if ff else [[h, n, 1, 1], [c, n, -1, 0]])
        if ff:
            assert row["m"] is row["consume_at"] is None and row["data"] == "unchanged"
        else:
            assert [row[k] for k in ("consume_at", "measure_end", "m_ready")] == [c, c + 9, c + 11]
        events = row["events"]
        slots = []
        for k, (num, kind, a, z, targets, prev) in enumerate(events):
            assert num == k and prev == ([k - 1] if k else [])
            assert start <= a <= z <= e and (not k or events[k - 1][3] <= a)
            slots.extend([kind] * (z - a))
        if j in (0, 2):
            assert events[:-1] == rows[i + 1]["events"][:-8]
        costs = row["costs"]
        assert costs["factory_position_slots"] == 4 * sum(t in ("prepare", "herald") for t in slots)
        assert costs["resource_site_slots"] == sum(t in ("CX", "MZ") for t in slots)
        assert costs["buffer_state_slots"] == sum(not ff and h <= t < c for t in range(start, e))
        busy = sum(t in ("CX", "S", "S_DAG") for t in slots)
        assert costs["data_idle_site_slots"] == 14 * (e - start) - busy
        counts = row["counts"]
        assert counts["raw_in"] == n == counts["rejected"] + counts["produced"]
        assert counts["consumed"] == counts["meter_discarded"] == int(not ff)
    for k, v in avg.items():
        assert F(*v) == sum(F(*r["mass"]) * r["costs"][k] for r in rows)


GUARD = r"""
import os,sys,runpy,signal
from pathlib import Path
blocked=[]
calls=[]
stages=["measurement_checks.reader.certify","port_checks.reader.certify",
        "magic_checks.injection.replay","magic_checks.ledger.replay"]
def audit(event,args):
    if event.startswith(("socket.","subprocess.","os.spawn","os.exec","os.system")):
        blocked.append(event)
        raise RuntimeError
sys.addaudithook(audit)
class Barrier:
    def find_spec(self,name,*args):
        if name.split('.')[0] in 'ssip qldpc stim numpy scipy numba galois qiskit'.split() or name.split('.')[-1] in 'candidate producer action extract_ssip'.split():
            blocked.append(name)
            raise ImportError
sys.meta_path.insert(0,Barrier())
def trace(frame,event,arg):
    if event=="call" and frame.f_code.co_name in ("certify","replay"):
        name=frame.f_globals.get("__name__","")+"."+frame.f_code.co_name
        if name in stages:
            calls.append(name)
    if alarm and event=="c_call" and arg is os.write and frame.f_locals.get("fd")==1:
        signal.setitimer(signal.ITIMER_REAL,0.2)
def interrupt(sig,frame):
    calls.append("write_timeout")
    raise TimeoutError("private marker")
expected,log,alarm=sys.argv[1:4]
if alarm:
    signal.signal(signal.SIGALRM,interrupt)
del sys.argv[:4]
sys.setprofile(trace)
try:
    runpy.run_path(sys.argv[0],run_name="__main__")
finally:
    sys.setprofile(None)
    if alarm:
        signal.setitimer(signal.ITIMER_REAL,0)
    if log:
        Path(log).write_text(",".join(calls))
    assert not blocked and calls==stages[:int(expected)]+(["write_timeout"] if alarm else []),(blocked,calls)
"""


def cli(*args, guard=None, log="", alarm=False, stdout=subprocess.PIPE):
    cmd = [sys.executable, "-IBS"]
    if guard is not None:
        cmd += ["-c", GUARD, str(guard), log, "alarm" if alarm else ""]
    return subprocess.run([*cmd, SCRIPT, *args], stdout=stdout, stderr=subprocess.PIPE, timeout=12)


def reject(proc, status, reason):
    assert proc.returncode == 1 and proc.stdout == b"" and len(proc.stderr) <= 160
    assert json.loads(proc.stderr) == dict(status=status, violation=reason)


def test_isolation(tmp_path, report):
    p = tmp_path / "proof"
    p.write_bytes(report)
    for args, expected, hits in [
        (["export"], RAW, 0),
        (["check", EXAMPLE, "--digest", PIN], report, 4),
        (
            ["inspect", EXAMPLE, p, "--digest", PIN],
            wire(dict(status="checked", candidate=PIN, inspection=PROOF)),
            4,
        ),
    ]:
        proc = cli(*args, guard=hits)
        assert (proc.returncode, proc.stdout, proc.stderr) == (0, expected, b"")
    for limit in (0, 1108287):
        reject(
            cli("check", EXAMPLE, "--digest", PIN, "--max-work", str(limit), guard=0),
            "budget_exhausted",
            "work",
        )
    reject(cli("check", EXAMPLE, "--digest", "f" * 64, guard=0), "malformed", "binding")
    changed = json.loads(RAW)
    changed["body"]["claims"]["paths"][0]["m_ready"] -= 1
    p.write_bytes(seal(changed))
    reject(
        cli("check", p, "--digest", sha256(p.read_bytes()).hexdigest(), guard=4),
        "invalid_candidate",
        "m_ready",
    )
    reject(cli("check", tmp_path / ("sensitive" * 80), "--digest", PIN), "input_io", "unreadable")
    for arg in [["--digest", PIN], ["--max-work", "2", "--max-work", "3"], ["--dig", PIN]]:
        reject(cli("check", EXAMPLE, "--digest", PIN, *arg), "malformed", "arguments")


def test_budgets(api, report):
    assert api.WORK == 1108288
    for n in (-1, True, 2000001):
        with pytest.raises(ValueError, match="limit"):
            api.certify(RAW, PIN, max_work=n)
    for bad in [
        b" " * 250001,
        wire([0] * 30000),
        wire("x" * 513),
        wire(1 << 64),
        b"[" * 25 + b"]" * 25,
    ]:
        with pytest.raises(ValueError, match="json_limit"):
            api.certify(bad, PIN)
    for bad in [b" " * 500001, wire([0] * 60000)]:
        with pytest.raises(ValueError, match="json_limit"):
            api.inspect(RAW, PIN, bad)
    with pytest.raises(ValueError, match="immutable_input"):
        api.certify(bytearray(RAW), PIN)
    with pytest.raises(ValueError, match="work"):
        api.inspect(RAW, PIN, report, max_work=1108287)


@pytest.mark.skipif(sys.platform != "linux", reason="Linux descriptor and resource controls")
def test_real_delivery_and_blocked_input(tmp_path, report):
    base = [sys.executable, "-IBS", SCRIPT]
    closed = 'import os,sys,runpy; os.close(1); del sys.argv[0]; runpy.run_path(sys.argv[0],run_name="__main__")'
    reject(
        subprocess.run(
            [*base[:2], "-c", closed, SCRIPT, "export"], capture_output=True, timeout=12
        ),
        "output_io",
        "delivery",
    )
    limit = 'import resource,sys,runpy; n=int(sys.argv.pop(1)); resource.setrlimit(resource.RLIMIT_FSIZE,(n,n)); del sys.argv[0]; runpy.run_path(sys.argv[0],run_name="__main__")'
    for command, size in [
        (["export"], len(RAW)),
        (["check", EXAMPLE, "--digest", PIN], len(report)),
    ]:
        with (tmp_path / "short").open("wb") as f:
            proc = subprocess.run(
                [*base[:2], "-c", limit, str(size - 1), SCRIPT, *command],
                stdout=f,
                stderr=subprocess.PIPE,
                timeout=12,
            )
        assert (tmp_path / "short").stat().st_size == size - 1
        assert proc.returncode == 1 and json.loads(proc.stderr) == dict(
            status="output_io", violation="delivery"
        )
    for mode in ("full", "broken"):
        r, w = os.pipe()
        try:
            if mode == "full":
                os.set_blocking(w, False)
                with pytest.raises(BlockingIOError):
                    while True:
                        os.write(w, b"A" * 4096)
            else:
                os.close(r)
            result = subprocess.run([*base, "export"], stdout=w, stderr=subprocess.PIPE, timeout=12)
            assert result.returncode == 1 and json.loads(result.stderr)["status"] == "output_io"
        finally:
            if mode == "full":
                os.close(r)
            os.close(w)
    fifo = tmp_path / "fifo"
    os.mkfifo(fifo)
    with pytest.raises(subprocess.TimeoutExpired):
        subprocess.run([*base, "check", fifo, "--digest", PIN], capture_output=True, timeout=1)


# Dot paths below address the candidate body, or the inspection body for '@'.
# A leading ! on the violation indicates a malformed type, field set or shape.
FAULTS = [
    ("request.gate", "T_DAG", "request"),
    ("request.deadline", 167, "request"),
    ("request.count", True, "!request"),
    ("request.count", 1.0, "!request"),
    ("request.min_on_time", [14, 16], "!request"),
    ("instrument.magic.1.1.0", -1, "magic"),
    ("instrument.magic.0.0", [0, 1, 1], "magic"),
    ("instrument.magic.0.0", [0, 2, 4], "!magic"),
    ("instrument.magic.0.0.2", 0, "!magic"),
    ("instrument.axes.1", "+XIIIIXXXIIIIXX", "axes"),
    ("instrument.gates.cx", "reverse", "cx"),
    ("instrument.gates.cx.0", ["CX", 15, 0], "cx"),
    ("instrument.gates.cx", "pop", "!cx"),
    ("instrument.gates.mz.0.0", "MX", "meter"),
    ("instrument.gates.mz.0.2", "s", "meter"),
    ("instrument.gates.if_one.0.0", "S_DAG", "odd"),
    ("instrument.gates.if_one", "pop", "!odd"),
    ("instrument.gates.if_one.0", ["X", 15], "odd"),
    ("instrument.gates.if_zero", [["X", 7], ["X", 12], ["X", 13]], "!even"),
    ("instrument.resource", 14, "resource"),
    ("instrument.depends.correct.0", "s", "depends"),
    ("instrument.latency", 1, "latency"),
    ("model.unknown.output_quality", 0, "!model"),
    ("model.unknown.calibration", "measured", "model"),
    ("model.policy", "correlated", "model"),
    ("model.recycle.value", 1, "model"),
    ("model.attempt_limit.value", 3, "model"),
    ("model.width.unit", "qubit", "model"),
    ("cases.0.yield.value", [1, 2], "cases"),
    ("cases.0.prepare.source", "calibrated", "cases"),
    ("cases.0.open.value", 147, "cases"),
    ("claims.ideal", "pop", "!ideal"),
    ("claims.ideal.1.after", [1, 0, 0, 1], "!after"),
    ("claims.ideal.0.after", None, "!after"),
    ("claims.ideal.0.p_s", [-1, -1], "!p_s"),
    ("claims.ideal.0.outcomes", "reverse", "outcomes"),
    ("claims.ideal.0.outcomes.0.conditional", [0, 1], "outcomes"),
    ("claims.ideal.12.outcomes.1.after_xyz.0.1", -1, "outcomes"),
    ("claims.ideal.13.ready", 138, "ready"),
    ("claims.paths.0.attempts.0.3", 143, "attempts"),
    ("claims.paths.0.attempts", "repeat", "!attempts"),
    ("claims.paths.2.attempts.1.1", 143, "attempts"),
    ("claims.paths.4.attempts", "repeat", "!attempts"),
    ("claims.paths.4.m", 0, "!m"),
    ("claims.paths.4.counts.consumed", 1, "counts"),
    ("claims.paths.4.counts.stock_peak", 1, "counts"),
    ("claims.paths.4.counts.rejected", 1, "counts"),
    ("claims.paths.0.counts.rejected", 2, "counts"),
    ("claims.paths.1.counts.recycled", 1, "counts"),
    ("claims.paths.1.counts.meter_discarded", 0, "counts"),
    ("claims.paths.1.counts.stock_end", -1, "counts"),
    ("claims.paths.1.counts.stock_peak", 2, "counts"),
    ("claims.paths.1.consume_at", 144, "consume_at"),
    ("claims.paths.0.m_ready", 157, "m_ready"),
    ("claims.paths.0.ready_or_abort", 157, "ready_or_abort"),
    ("claims.paths.3.status", "late", "status"),
    ("claims.paths.8.status", "exhausted", "status"),
    ("claims.paths.8.costs.elapsed_slots", 27, "costs"),
    ("claims.paths.0.costs.buffer_state_slots", 24, "costs"),
    ("claims.paths.0.costs.factory_position_slots", 0, "costs"),
    ("claims.paths.0.costs.resource_site_slots", 13, "costs"),
    ("claims.paths.0.costs.data_wait_site_slots", 0, "costs"),
    ("claims.summary.0.on_time", [19, 20], "on_time"),
    ("claims.summary.0.expected_counts.raw_in", [1, 1], "expected_counts"),
    ("claims.summary.0.ready_quantiles.0", 166, "ready_quantiles"),
    ("claims.summary.0.meets_target", 1, "!meets_target"),
    ("parent.body.ports.body.frame.z_logicals.0", [1, 4, 6], "measurement_pin"),
    ("parent.body.ports.body.operations.S.gates.0.1", 4, "measurement_pin"),
    ("parent.body.ssip.body.command", "do not execute", "measurement_pin"),
    ("parent.body.ssip.body.NewQubits", "pop", "measurement_pin"),
    ("pins.inspection", "0" * 64, "pins"),
    ("pins.measurement", "0" * 64, "pins"),
    ("path", "untrusted", "!body"),
    ("@scope", "hardware", "inspection_mismatch"),
    ("@action.outcomes.0.pending", ["S"], "!action"),
    ("@paths.0.events.3.5", [3], "inspection_mismatch"),
    ("@paths.2.events.5.1", "issue", "inspection_mismatch"),
    ("@paths.2.events.6.4.1", "token:1", "inspection_mismatch"),
    ("@paths.0.events.0.5", [1], "!events"),
    ("@paths.1.events.0.2", 139, "inspection_mismatch"),
    ("@paths.0.inventory.0.3", 2, "inspection_mismatch"),
    ("@paths.0.events.8.1", "feedback_wait", "inspection_mismatch"),
    ("@paths.4.events.6.1", "ready", "inspection_mismatch"),
]


@pytest.mark.parametrize("path,value,reason", FAULTS)
def test_resealed(path, value, reason, tmp_path, report):
    inspect = path.startswith("@")
    obj = json.loads(report if inspect else RAW)
    row = obj["body"]
    *keys, key = path.lstrip("@").split(".")
    for k in keys:
        row = row[int(k) if k.isdigit() else k]
    key = int(key) if key.isdigit() else key
    old = row.get(key) if isinstance(row, dict) else row[key]
    assert wire(old) != wire(value)
    row[key] = {
        "pop": lambda: old[:-1],
        "reverse": lambda: old[::-1],
        "repeat": lambda: old + [old[-1]],
    }.get(str(value), lambda: value)()
    if path.startswith("parent."):
        parent = obj["body"]["parent"]
        for k in ("ports", "ssip"):
            seal(parent["body"][k])
        seal(parent)
    if path.endswith(".conditional"):
        row_copy = obj["body"]["claims"]["ideal"][0]["outcomes"]
        row_copy[1]["conditional"] = [1, 1]
    raw = seal(obj)
    pin = sha256(raw).hexdigest()
    assert pin not in (PIN, PROOF)
    bad = tmp_path / "changed.json"
    bad.write_bytes(raw)
    proc = (
        cli("inspect", EXAMPLE, bad, "--digest", PIN)
        if inspect
        else cli("check", bad, "--digest", pin)
    )
    (tmp_path / "diagnostic.json").write_bytes(
        wire(
            dict(
                path=path,
                change=value,
                pin=pin,
                rc=proc.returncode,
                stdout=len(proc.stdout),
                error=json.loads(proc.stderr),
            )
        )
    )
    reject(proc, "malformed" if reason.startswith("!") else "invalid_candidate", reason.lstrip("!"))


def test_wire_errors(tmp_path):
    obj = json.loads(RAW)
    obj["schema"] += ".other"
    bad = tmp_path / "bad"
    for raw, reason in [
        (RAW + b"\n", "noncanonical"),
        (RAW + b"0", "invalid_json"),
        (RAW[:-1], "invalid_json"),
        (b'{"a":1,"\\u0061":2}', "invalid_json"),
        (b'{"x":NaN}', "invalid_json"),
        (RAW.replace(b"unknown", b"unheard"), "digest"),
        (seal(obj), "schema"),
    ]:
        bad.write_bytes(raw)
        reject(
            cli("check", bad, "--digest", sha256(raw).hexdigest()),
            "unsupported" if reason == "schema" else "malformed",
            reason,
        )


@pytest.mark.skipif(sys.platform != "linux", reason="Linux pipe capacity and SIGALRM")
@pytest.mark.parametrize(
    "op,partial", [("export", False), ("check", False), ("inspect", False), ("check", True)]
)
def test_delivery_alarm(op, partial, tmp_path, report):
    import fcntl

    proof = tmp_path / "inspection"
    proof.write_bytes(report)
    args = (
        [] if op == "export" else [EXAMPLE, *([proof] if op == "inspect" else []), "--digest", PIN]
    )
    r, w = os.pipe()
    try:
        capacity = fcntl.fcntl(w, fcntl.F_SETPIPE_SZ, 4096)
        if partial:
            actual = fcntl.fcntl(w, fcntl.F_GETPIPE_SZ)
            assert 0 < actual < len(report), f"pipe capacity={actual}, report={len(report)}"
        initial = b"" if partial else b"X" * capacity
        assert os.write(w, initial) == len(initial)
        proc = cli(
            op,
            *args,
            stdout=w,
            guard=0 if op == "export" else 4,
            log=tmp_path / "trace",
            alarm=True,
        )
        os.set_blocking(r, False)
        delivered = os.read(r, capacity)
        assert delivered == (report[:capacity] if partial else initial)
        assert proc.returncode == 1 and len(proc.stderr) <= 160
        assert json.loads(proc.stderr) == dict(status="timeout", violation="interrupted")
    finally:
        os.close(r)
        os.close(w)


def _tracked_rejection(tmp_path, obj, inspection, path, reason, stages=0, status="malformed"):
    raw = seal(obj)
    pin = sha256(raw).hexdigest()
    assert pin not in (PIN, PROOF)
    bad = tmp_path / "changed.json"
    bad.write_bytes(raw)
    args = (
        ["inspect", EXAMPLE, bad, "--digest", PIN]
        if inspection
        else ["check", bad, "--digest", pin]
    )
    trace = tmp_path / "trace"
    proc = cli(*args, guard=stages, log=trace)
    reject(proc, status, reason)
    (tmp_path / "diagnostic.json").write_bytes(
        wire(
            dict(
                path=path,
                pin=pin,
                rc=proc.returncode,
                stdout=len(proc.stdout),
                error=json.loads(proc.stderr),
                calls=trace.read_text(),
            )
        )
    )


@pytest.mark.parametrize("inspection", [False, True])
@pytest.mark.parametrize("schema,status", [(False, "malformed"), ("future.v2", "unsupported")])
def test_schema_type(tmp_path, report, inspection, schema, status):
    obj = json.loads(report if inspection else RAW)
    obj["schema"] = schema
    _tracked_rejection(tmp_path, obj, inspection, "schema", "schema", status=status)


@pytest.mark.parametrize(
    "path,value,reason",
    [
        ("instrument.axes", [], "axes"),
        ("cases.0.yield.value", [6, 8], "cases"),
        ("claims.ideal.0.p_s", [1, 0], "p_s"),
        ("claims.ideal.0.outcomes.1.joint_given_supply", [2, 4], "outcomes"),
        ("claims.ideal.0.outcomes.0.before_xyz.2", [2, 0, 2], "outcomes"),
        ("claims.ideal.1.ready", 138, "ready"),
        ("claims.paths.0.counts.raw_in", True, "counts"),
        ("claims.paths.0.costs.unknown", 1, "costs"),
        ("claims.paths.0.attempts", "large", "attempts"),
        ("claims.paths.4.m_ready", 100, "m_ready"),
        ("claims.summary.0.late", [3, 0], "late"),
        ("claims.summary.1.expected_costs.wait_slots", [1, -1], "expected_costs"),
        ("claims.summary.2.ready_quantiles", [1, 2], "ready_quantiles"),
        ("@future", 0, "inspection"),
        ("@frame.axes.2.phase", False, "frame"),
        ("@action.outcomes.1.gram.0.0.0", [0, 0, 2], "action"),
        ("@action.outcomes.0.correction", [], "action"),
        ("@ideal.1.outcomes", [], "outcomes"),
        ("@paths.0.events", "large", "events"),
        ("@paths.0.events.0.4.0", True, "events"),
        ("@paths.4.inventory", [[1, 1, 1, 1]], "inventory"),
        ("@summary.0.on_time_by_s.0", [1, 0], "on_time_by_s"),
        ("@assumptions.declared.0", 0, "assumptions"),
        ("@assumptions.cases.0.yield.value", [1, 0], "cases"),
    ],
)
def test_preflight_order(tmp_path, report, path, value, reason):
    inspection = path.startswith("@")
    obj = json.loads(report if inspection else RAW)
    row = obj["body"]
    *keys, key = path.lstrip("@").split(".")
    for k in keys:
        row = row[int(k) if k.isdigit() else k]
    if value == "large":
        value = [[]] * 46000 if inspection else [0] * 21000
    row[int(key) if key.isdigit() else key] = value
    status = "budget_exhausted" if path == "@paths.0.events" else "malformed"
    _tracked_rejection(tmp_path, obj, inspection, path, reason, status=status)


@pytest.mark.parametrize(
    "attack,reason,stages",
    [
        ("yield_and_ledger", "cases", 0),
        ("double_phase", "odd", 0),
        ("delivered_means", "expected_costs", 4),
        ("cut_late", "costs", 4),
        ("on_time", "on_time", 4),
        ("inspection_rate", "inspection_mismatch", 4),
    ],
)
def test_linked_claims(tmp_path, report, attack, reason, stages):
    inspection = attack == "inspection_rate"
    obj = json.loads(report if inspection else RAW)
    b = obj["body"]
    tables = b if inspection else b["claims"]
    paths, summary = tables["paths"], tables["summary"]
    baseline = summary[0]
    if attack == "yield_and_ledger":
        # Case Y supplies a complete, internally consistent replacement.
        b["cases"][0]["yield"] = b["cases"][1]["yield"]
        paths[:10] = [dict(r, case="B") for r in paths[10:20]]
        summary[0] = dict(summary[1], case="B")
    elif attack == "double_phase":
        b["instrument"]["gates"]["if_one"] *= 2
    elif attack == "delivered_means":
        for name in ("counts", "costs"):
            for k in baseline["expected_" + name]:
                mean = sum(F(*r["mass"]) * r[name][k] for r in paths[:10] if r["path"] != "FF") / F(
                    15, 16
                )
                baseline["expected_" + name][k] = [mean.numerator, mean.denominator]
    elif attack == "cut_late":
        # Charge the last late path only through 168, dropping three S-dag slots.
        late = paths[8]
        late["ready_or_abort"] = 168
        for group, deltas in [
            ("counts", dict(s_dag=3)),
            (
                "costs",
                dict(
                    elapsed_slots=3,
                    data_site_slots=42,
                    data_busy_site_slots=3,
                    data_idle_site_slots=39,
                ),
            ),
        ]:
            for k, delta in deltas.items():
                late[group][k] -= delta
                means = baseline["expected_" + group]
                value = F(*means[k]) - F(3, 64) * delta
                means[k] = [value.numerator, value.denominator]
    else:
        baseline["on_time"] = [55, 64]
    _tracked_rejection(
        tmp_path,
        obj,
        inspection,
        attack,
        reason,
        stages,
        "malformed" if attack == "double_phase" else "invalid_candidate",
    )
