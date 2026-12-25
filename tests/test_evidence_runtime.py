"""Cross-protocol counterexamples for the checkout-only evidence transport."""

from dataclasses import replace
from hashlib import sha256
from importlib import import_module
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
from typing import NamedTuple

import pytest

ROOT = Path(__file__).resolve().parents[1]
BAD = "0" * 64
OPS = ("export", "check", "inspect")


class Case(NamedTuple):
    name: str
    package: str
    example: str
    cost: int
    ceiling: int
    candidate_limits: tuple
    inspection_limits: tuple
    sizes: tuple
    pins: tuple

    @property
    def option(self):
        return "--max-gates" if self.name == "logical_ports" else "--max-work"

    @property
    def modern(self):
        return self.name in ("magic_supply", "four_site_measurement")

    def receipt(self):
        return encode(dict(status="checked", candidate=self.pins[0], inspection=self.pins[1]))

    def args(self, folder, cmd, *extra, pin=None, root=ROOT):
        args = [root / "scripts" / (self.name + ".py"), cmd]
        if cmd != "export":
            args += [folder / self.name]
            if cmd == "inspect":
                args += [folder / (self.name + ".proof")]
            args += ["--digest", pin or self.pins[0]]
        return [*args, *extra]


# Independent admission limits in the same order as needs() and witnesses().
LIMIT_FIELDS = (
    "max_bytes",
    "max_payload_items",
    "max_payload_depth",
    "max_string_length",
    "max_integer_bits",
)
CASES = (
    Case(
        "logical_ports",
        "port_checks",
        "",
        139,
        1024,
        (100_000, 12_000, 20, 256, 64),
        (500_000, 60_000, 20, 256, 64),
        (3689, 15215, 179),
        (
            "dad9cfe9746b9ca470055a67b8e3149373b6a6d9f87a83035e79714be9ee8e6b",
            "57485eecf9edc0a07b05d8a68ba7eb215402f3592d6498d0a416635525df7fee",
            "62a80826d05e082beb3fb4ea377543f97fe362a359aab8aca24a506d32858320",
        ),
    ),
    Case(
        "logical_measurement",
        "measurement_checks",
        "steane_zz",
        832160,
        2000000,
        (250_000, 30_000, 24, 512, 64),
        (500_000, 60_000, 24, 512, 64),
        (8786, 8899, 179),
        (
            "6dce95f847422aea3d792290520dc1c99e4eec4c4f749f4e03990d711f355127",
            "99aa4624cf2dd235119a891c2344678a4a4ed236ec2f8578ba0ff66645b4bf58",
            "b6ae7139685b87acc316e43a26e6309128ea6a4a920847d915fbb0da07a72ea9",
        ),
    ),
    Case(
        "magic_supply",
        "magic_checks",
        "steane_t_supply",
        1108288,
        2000000,
        (250_000, 30_000, 24, 512, 64),
        (500_000, 60_000, 24, 512, 64),
        (46750, 65139, 179),
        (
            "a5b523dfede73182b9885f4a08df5290c8f524ab58826242b1e3fa53880a47c4",
            "e429184bad8b1aec36ac911330cef98eb2d010c7cfdb67070baa4750e78536d5",
            "274acecb612add87c73f6ed89f6514851e5b90d47fe84456e5ec9ac7361e420a",
        ),
    ),
    Case(
        "four_site_measurement",
        "four_site_checks",
        "css_4_2_2_xx",
        38010880,
        40000000,
        (400_000, 100_000, 20, 256, 32),
        (500_000, 120_000, 20, 256, 32),
        (169580, 170922, 179),
        (
            "1f84d6c6c38fb3e0837ebfc81356380759df816bc73622198de2f512fadc8431",
            "5f4eb890f21c87bbd43885c9a8ed8910c550c81d383eedd480eba1ed6642c2bb",
            "9a94b5931d1d0e62eb0d7fc53b5a43737433fa9e35bfb6af63396e2f035d795b",
        ),
    ),
)
PORTS, ZZ, MAGIC, XX = CASES


def encode(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("ascii")


def sha(raw):
    return sha256(raw).hexdigest()


def seal(obj):
    pair = dict(schema=obj["schema"], body=obj["body"])
    return encode({**pair, "sha256": sha(encode(pair))})


def run(folder, *args, stdout=subprocess.PIPE):
    return subprocess.run(
        [sys.executable, "-IBS", *args],
        cwd=folder,
        timeout=20,
        stdout=stdout,
        stderr=subprocess.PIPE,
    )


def diagnostic(reason, status="malformed"):
    return encode(dict(status=status, violation=reason)) + b"\n"


def refused(proc, label, reason, status="malformed", rc=1):
    assert (proc.returncode, proc.stdout, proc.stderr) == (rc, b"", diagnostic(reason, status)), (
        label,
        (status, reason),
        rc,
    )


def success(proc, c, cmd):
    i = OPS.index(cmd)
    assert (proc.returncode, proc.stderr, len(proc.stdout), sha(proc.stdout)) == (
        0,
        b"",
        c.sizes[i],
        c.pins[i],
    ), (c.name, cmd)
    return proc.stdout


@pytest.fixture(scope="module")
def api():
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        yield import_module("evidence_runtime"), import_module("evidence_wire")
    finally:
        sys.path.pop(0)


@pytest.fixture(scope="module")
def outputs(tmp_path_factory):
    folder = tmp_path_factory.mktemp("positive")
    return {c: generate(c, folder) for c in CASES}


def generate(c, folder):
    raw = success(run(folder, *c.args(folder, "export")), c, "export")
    (folder / c.name).write_bytes(raw)
    proof = success(run(folder, *c.args(folder, "check")), c, "check")
    (folder / (c.name + ".proof")).write_bytes(proof)
    return raw, proof


def put(folder, c, raw, proof):
    (folder / c.name).write_bytes(raw)
    (folder / (c.name + ".proof")).write_bytes(proof)


# Independent of the readers. Count argument-file opens (including failed ones),
# stream reads and downstream calls. Never iterate an argument from a live frame.
GUARD = r"""
import hashlib,json,os,runpy,sys
from pathlib import Path
root,mode,*sys.argv=sys.argv[1:]
root=Path(root)
examples=(root/'examples').resolve()
blocked=[]; io=[]; calls=[]
def deny(x):
    blocked.append(x)
    raise RuntimeError(x)
class Block:
    def find_spec(self,n,*a):
        top=n.split('.')[0]
        if top in "static_memory static_checks memory_checks rate_optimum qldpc stim numpy scipy galois numba cvxpy ssip tqec qiskit".split() or n=="qeclang.circuits.stim_backend":
            deny(n)
        if n.split('.')[-1] in ('candidate','action','producer','extract_ssip'):
            deny(n)
        if mode=='core' and top=='qeclang':deny(n)
        if mode=='four_site_measurement' and (top=='magic_checks' or n in ('measurement_checks.reader','measurement_checks.merge')):deny(n)
def audit(e,a):
    if e.startswith(('socket.','subprocess.','os.exec','os.spawn','os.system')):deny(e)
    if e=='open' and isinstance(a[0],(str,bytes)):
        path=os.fsdecode(a[0])
        if Path(path).resolve().is_relative_to(examples):deny(path)
        if path in inputs:io.append(('open',path))
inputs=set(sys.argv[2:])
sys.addaudithook(audit)
sys.meta_path.insert(0,Block())
watch=set('_feedback _frame verify _push _compose cross_check replay build_reference _amplitudes _moment _pure'.split())
def observe(f,e,arg):
    if e not in ('call','c_call'):return
    name=f.f_code.co_name
    if e=='call' and name in watch:
        owner=f.f_globals.get('__name__','')
        if '_checks.' in owner or name=='build_reference':calls.append(owner+'.'+name)
    if e=='c_call' and name=='snapshot' and getattr(arg,'__name__','')=='read':
        io.append(('read',str(f.f_locals['path'])))
if mode in ('core','wire'):
    sys.path.insert(0,str(root/'scripts'))
    if mode=='core':
        import evidence_runtime
    else:
        sys.path.append(str(root/'src'))
        import evidence_wire
else:
    sys.setprofile(observe)
    try:runpy.run_path(sys.argv[0],run_name='__main__')
    except SystemExit as exc:rc=exc.code
    finally:sys.setprofile(None)
local=set(); library=[]
for n,m in list(sys.modules.items()):
    p=getattr(m,'__file__',None)
    if n.split('.')[0]=='qeclang':
        stem=root/'src'/Path(*n.split('.'))
        assert p and Path(p).resolve() in (stem.with_suffix('.py'),stem/'__init__.py'),(n,p)
        library.append(n)
    elif p and Path(p).resolve().is_relative_to(root):
        assert Path(p).resolve()==(root/'scripts'/Path(*n.split('.'))).with_suffix('.py'),(n,p)
        local.add(n)
expected={'evidence_runtime'}
if mode!='core':
    expected.add('evidence_wire')
    pin=('96ecd72ed9961891a37a19d4fc77ebda46af76eb367d4952f0f8e66f05198cc0'
         if mode=='four_site_measurement' else '70246abb058808f4d7feb923fc3f1b7dd8412f8cc6cf4d8d9d68663b898b39ef')
    assert hashlib.sha256(('\n'.join(sorted(library))+'\n').encode()).hexdigest()==pin,library
if mode not in ('core','wire'):
    expected.update(('port_checks.contract','port_checks.reader'))
    if mode!='logical_ports':expected.add('measurement_checks.amplitudes')
    if mode in ('logical_measurement','magic_supply'):expected.update(('measurement_checks.reader','measurement_checks.merge'))
    if mode=='magic_supply':expected.update(('magic_checks.reader','magic_checks.injection','magic_checks.ledger'))
    if mode=='four_site_measurement':expected.update(('four_site_checks.reader','four_site_checks.branches'))
assert not blocked and local==expected,(blocked,local)
if mode not in ('core','wire'):
    from collections import Counter
    Path("trace").write_text(json.dumps([io,Counter(calls),list(dict.fromkeys(calls))]))
    sys.exit(rc)
"""


def test_import_surface(tmp_path):
    for mode in ("core", "wire"):
        p = run(tmp_path, "-c", GUARD, ROOT, mode)
        assert (p.returncode, p.stdout, p.stderr) == (0, b"", b""), mode

    for ancestor in ("work", "examples"):
        clone = tmp_path / ancestor / "clone"
        (clone / "scripts").mkdir(parents=True)
        shutil.copy(ROOT / "scripts/evidence_runtime.py", clone / "scripts")
        p = run(tmp_path, "-c", GUARD, clone, "core")
        assert (p.returncode, p.stdout, p.stderr) == (0, b"", b""), clone

    # Access relative to the child cwd, without an "examples" path component.
    example = "logical/steane_zz.json"
    assert (ROOT / "examples" / example).is_file()
    probe = GUARD + f"\nPath({example!r}).read_bytes()"
    p = run(ROOT / "examples", "-c", probe, ROOT, "core")
    assert p.returncode == 1 and p.stderr.endswith(f"RuntimeError: {example}\n".encode()), p.stderr


def test_exception_identity(tmp_path):
    script = """
import sys,importlib
sys.path[:0]=sys.argv[1:3]
for name in sys.argv[3:]:importlib.import_module(name)
import evidence_runtime as e, evidence_wire as w, static_memory as s
import mobile_memory,platform_compare
from static_checks import contract as k
from port_checks import contract as c,reader
assert 'rate_optimum.e2_record' in sys.modules
assert reader.Rejection is k.Rejection is e.Rejection is w.Rejection
assert mobile_memory.Rejection is platform_compare.Rejection is e.Rejection
assert (k.fields,k.require,k.equal,k.wire,k.read)==(e.fields,e.require,w.equal,w.wire,w.read)
assert c.envelope is w.envelope and c.digest is w.digest
assert c.digest(data={'count':2})=='57413ce83ee1d989e384dfd3a82c6e2d9052a23c4204706bd2d7df11aa4c2d7c'
for m in s,mobile_memory,platform_compare:
    assert (m._Parser,m._read,m._send,m._reject)==(w.ExitParser,e.snapshot,e.send,w.reject)
for driver in ('magic_supply','four_site_measurement','logical_measurement','logical_ports'):
    m=importlib.import_module(driver)
    assert m.Rejection is e.Rejection
    assert (m._read,m._send,m._reject)==(e.snapshot,e.send,w.reject)
    assert m._Parser is (w.ExitParser if driver=='logical_ports' else w.Parser)
    if driver in ('magic_supply','four_site_measurement'):
        assert m.reader._admit is w.strict_body
for package in ('port_checks','measurement_checks','magic_checks','four_site_checks'):
    try:importlib.import_module(package+'.reader').certify(b'','bad')
    except k.Rejection as exc:assert (exc.status,exc.reason,exc.args)==('malformed','pin',('pin',))
    else:raise AssertionError(package)
"""
    names = ["static_memory", "port_checks.reader", "evidence_wire", "evidence_runtime"]
    for order in names, names[::-1]:
        p = run(tmp_path, "-c", script, ROOT / "scripts", ROOT / "src", *order)
        assert (p.returncode, p.stdout, p.stderr) == (0, b"", b""), order


def rejection(error, reason, func, *args, status="malformed", context=(), **kwargs):
    expected = (status, reason)
    label = (context, func.__module__, func.__qualname__, kwargs, expected)
    try:
        func(*args, **kwargs)
    except error as exc:
        assert (exc.status, exc.reason) == expected, label
    else:
        pytest.fail(f"Missing rejection for {label}")


def test_minimal_consumer(api):
    core, wire = api

    limits = import_module("qeclang.workflow.json_input").JSONLimits(512, 16, 3, 80, 4)

    def check(raw, pin):
        obj = wire.read(raw, limits)
        core.bind(raw, pin)
        body = core.body(obj, "fixture.counter.v1", digest=wire.digest, strict_schema=True)
        core.fields(body, "count", "keys")
        core.require(type(body["count"]) is int, "integer")
        core.require(body["count"] == 2, "count", "invalid_candidate")
        return body

    obj = dict(schema="fixture.counter.v1", body={"count": 2})
    raw = seal(obj)
    assert sha(encode(obj)) == "6ccef8da0f1dabcb8815a19ef13886213aee2732e11d92502a77caae21ec7ac2"
    assert sha(raw) == "376cfc0e86a53ff040114d68855506a773cd8a547c026df358bdb0efc41dd42d"
    assert wire.envelope(obj["schema"], check(raw, sha(raw))) == raw
    changed = seal(dict(obj, body={"count": 3}))
    rejection(core.Rejection, "binding", check, changed, sha(raw))
    for bad, reason, status in (
        (changed, "count", "invalid_candidate"),
        (seal(dict(obj, body={"count": True})), "integer", "malformed"),
        (seal(dict(obj, body={"count": 2, "x": 1})), "keys", "malformed"),
        (seal(dict(obj, schema="next")), "schema", "unsupported"),
        (raw.replace(b'":2', b'":3'), "digest", "malformed"),
    ):
        rejection(core.Rejection, reason, check, bad, sha(bad), status=status)


def needs(raw):
    # Root, keys, values and containers each count once.
    items, depth, chars, bits = 0, 0, 0, 0

    def visit(v, d=0):
        nonlocal items, depth, chars, bits
        items += 1
        if type(v) in (list, dict):
            depth = max(depth, d + 1)
            for x in v:
                visit(x, d + 1)
                if type(v) is dict:
                    visit(v[x], d + 1)
        elif type(v) is str:
            chars = max(chars, len(v))
        elif type(v) is int:
            bits = max(bits, v.bit_length())

    visit(json.loads(raw))
    return len(raw), items, depth, chars, bits


def witnesses(limits):
    b, items, depth, chars, bits = limits
    k = (b + 201) // 203
    size = b - 1 - 3 * k
    raw = encode(["x" * (size // k + (i < size % k)) for i in range(k)])
    yield raw, raw[:-2] + b'x"]'
    yield encode([0] * (items - 1)), encode([0] * items)
    nested = b"[" * depth + b"0" + b"]" * depth
    yield nested, b"[" + nested + b"]"
    yield encode("a" * chars), encode("a" * (chars + 1))
    yield encode((1 << bits) - 1), encode(1 << bits)


def test_json_boundaries(api, outputs, tmp_path):
    core, w = api
    json_input = import_module("qeclang.workflow.json_input")

    def limited(label, func, *args):
        rejection(
            core.Rejection, "json_limit", func, *args, status="budget_exhausted", context=label
        )

    for c, (candidate, proof) in outputs.items():
        r = import_module(c.package + ".reader")
        for cmd, declared, limits, raw in (
            ("check", r.INPUT, c.candidate_limits, candidate),
            ("inspect", r.OUTPUT, c.inspection_limits, proof),
        ):
            cap = json_input.JSONLimits(**dict(zip(LIMIT_FIELDS, limits, strict=True)))
            assert declared == cap, (c.name, cmd, "declared limits", cap)
            for key, n in zip(LIMIT_FIELDS, needs(raw), strict=True):
                label = (c.name, cmd, "real payload", key, n)
                assert w.read(raw, replace(cap, **{key: n})) == json.loads(raw), label
                limited((*label, "one less"), w.read, raw, replace(cap, **{key: n - 1}))

            # Only the legacy readers compare an admitted inspection as opaque bytes.
            status, reason = (
                ("invalid_candidate", "inspection_mismatch")
                if cmd == "inspect" and not c.modern
                else ("malformed", "envelope")
            )
            pairs = zip(LIMIT_FIELDS, limits, witnesses(limits), strict=True)
            for i, (key, n, (exact, over)) in enumerate(pairs):
                label = (c.name, cmd, key, n)
                assert (needs(exact)[i], needs(over)[i]) == (n, n + 1), label
                assert w.read(exact, cap) == json.loads(exact), label
                limited(label, w.read, over, cap)
                if cmd == "check":
                    rejection(core.Rejection, reason, r.certify, exact, sha(exact), context=label)
                    limited(label, r.certify, over, sha(over))
                else:
                    args = (candidate, c.pins[0])
                    rejection(
                        core.Rejection,
                        reason,
                        r.inspect,
                        *args,
                        exact,
                        status=status,
                        context=label,
                    )
                    limited(label, r.inspect, *args, over)

            label = (c.name, cmd, "snapshot", cap.max_bytes)
            path = tmp_path / "oversize"
            path.write_bytes(b"x" * (cap.max_bytes + 5))
            assert len(core.snapshot(path, cap)) == cap.max_bytes + 1, label
            limited(label, core.pinned_example, path, cap, BAD)
            path.write_bytes(raw)
            rejection(
                core.Rejection, "example_digest", core.pinned_example, path, cap, BAD, context=label
            )
    for raw in (
        b'{"x":1,"x":2}',
        b'[{"x":1,"x":2}]',
        b"NaN",
        b"Infinity",
        b"1e999",
        b'"\xff"',
        b"\xef\xbb\xbf{}",
        rb'"\ud800"',
        b"[",
        b"{}[]",
    ):
        rejection(core.Rejection, "invalid_json", w.read, raw, cap, context=raw)
    for raw in b"-0", b"{}\n", b" true":
        rejection(core.Rejection, "noncanonical", w.read, raw, cap, context=raw)
    assert w.wire(w.read(b"-0.0", cap)) == b"-0.0"
    rejection(core.Rejection, "immutable_input", w.read, bytearray(b"1"), cap)
    for a, b in [(1, True), (True, 1.0), (1, 1.0)]:
        rejection(core.Rejection, "typed", w.equal, a, b, "typed", context=(a, b))


def test_golden_triplets(tmp_path, outputs):
    for name in ("src", "scripts"):
        shutil.copytree(ROOT / name, tmp_path / name, ignore=shutil.ignore_patterns("__pycache__"))
    for c, (raw, proof) in outputs.items():
        source = (
            (ROOT / "examples/logical" / (c.example + ".json")).read_bytes()
            if c.example
            else encode(json.loads(outputs[ZZ][0])["body"]["ports"])
        )
        assert source == raw, c.name
        put(tmp_path, c, raw, proof)
        for cmd in ("check", "inspect"):
            data = success(run(tmp_path, *c.args(tmp_path, cmd, root=tmp_path)), c, cmd)
            assert data == (proof if cmd == "check" else c.receipt()), c.name


def test_cli_grammar(tmp_path, outputs):
    for c in CASES:
        put(tmp_path, c, *outputs[c])
        args = c.args(tmp_path, "check")
        rc = 2 if c == PORTS else 1
        for invalid in (args[:-2], args + ["--unknown"], [*args[:-2], "--dig", args[-1]]):
            refused(run(tmp_path, *invalid), invalid, "arguments", rc=rc)
        for repeated in (
            [*args[:-1], BAD, "--digest", args[-1]],
            args + [c.option, "0", c.option, str(c.cost)],
        ):
            p = run(tmp_path, *repeated)
            if c == PORTS:
                success(p, c, "check")
            else:
                refused(p, repeated, "arguments")
        digits = str(c.cost)
        for value in ("+" + digits, digits[0] + "_" + digits[1:], "٠" + digits, "0" + digits):
            p = run(tmp_path, *args, c.option, value)
            if c == XX and not value.startswith("0"):
                refused(p, (c.name, value), "limit")
            else:
                success(p, c, "check")
        if c == XX:
            for bad in ("-0", " 1", "1_0"):
                refused(run(tmp_path, *args, c.option, bad), bad, "limit")
        huge = "9" * (sys.int_info.default_max_str_digits + 1)
        refused(
            run(tmp_path, *args, c.option, huge),
            c.name,
            "limit" if c == XX else "arguments",
            rc=rc,
        )
        refused(run(tmp_path, *args[:-1], args[-1].upper()), c.name, "pin")
        refused(
            run(tmp_path, args[0], "check", "absent", "--digest", "bad"),
            c.name,
            "unreadable",
            "input_io",
        )
        help_run = run(tmp_path, args[0], "--help")
        assert (help_run.returncode, help_run.stderr) == (0, b"") and b"usage:" in help_run.stdout
    refused(
        run(tmp_path, *PORTS.args(tmp_path, "export", "--external")),
        "no-site",
        "package",
        "dependency_missing",
    )


def test_error_precedence(tmp_path, outputs):
    for c, (raw, proof) in outputs.items():

        def fault(
            label, reason, status="malformed", *, candidate=raw, inspection=None, pin=None, extra=()
        ):
            put(tmp_path, c, candidate, inspection if inspection is not None else proof)
            cmd = "check" if inspection is None else "inspect"
            args = c.args(tmp_path, cmd, *extra, pin=pin or sha(candidate))
            refused(run(tmp_path, *args), (c.name, cmd, label, extra), reason, status)

        zero = (c.option, "0")
        under = "gate_budget" if c == PORTS else "work"
        stale = encode(dict(json.loads(raw), sha256=BAD))
        fault("two hashes", "digest" if c.modern else "binding", candidate=stale, pin=BAD)
        fault("two keys", "envelope" if c.modern else "binding", candidate=b"{}", pin=BAD)
        fault("oversize syntax", "json_limit", "budget_exhausted", candidate=b"!" * 400001, pin=BAD)
        fault("bad I and pin", "envelope" if c == MAGIC else "pin", inspection=b"{}", pin="bad")
        fault(
            "syntax and work",
            under if c == XX else "invalid_json",
            "budget_exhausted" if c == XX else "malformed",
            inspection=b"[",
            extra=zero,
        )
        obj = json.loads(raw)
        obj["body"]["extra"] = 1
        fault("keys and work", "body", candidate=seal(obj), extra=zero)
        for version in False, "future":
            status = "malformed" if version is False and c.modern else "unsupported"
            fault(
                "candidate schema",
                "schema",
                status,
                candidate=seal(dict(json.loads(raw), schema=version)),
            )
            fault(
                "proof schema",
                "schema" if c.modern else "inspection_mismatch",
                status if c.modern else "invalid_candidate",
                inspection=seal(dict(json.loads(proof), schema=version)),
            )
        if c == MAGIC:
            obj = json.loads(raw)
            obj["body"].update(claims={}, request=None)
            fault("claims before request", "claims", candidate=seal(obj))
            fault("work before claims", "work", "budget_exhausted", candidate=seal(obj), extra=zero)
        if c == PORTS:
            obj = json.loads(raw)
            table = obj["body"]["operations"]["H"]
            table["gates"][0][0] = "T"
            fault("stale gate", "gate_digest", candidate=seal(obj), extra=zero)
            table["gate_sha256"] = sha(encode(table["gates"]))
            fault(
                "bad gate", "nonunitary_or_unknown", "unsupported", candidate=seal(obj), extra=zero
            )


def traced(folder, c, cmd, *extra, pin=None):
    args = c.args(folder, cmd, *extra, pin=pin)
    log = folder / "trace"
    log.unlink(missing_ok=True)
    p = run(folder, "-c", GUARD, ROOT, c.name, *args)
    assert log.exists(), (args, p.stderr)
    io, calls, order = json.loads(log.read_bytes())
    assert io == [
        [op, str(path)] for path in args[2 : 2 + OPS.index(cmd)] for op in ("open", "read")
    ], args
    return p, calls, order


def test_budgets(api, outputs, tmp_path):
    core, _ = api
    for c, (raw, proof) in outputs.items():
        r = import_module(c.package + ".reader")
        put(tmp_path, c, raw, proof)
        for cmd, func, args in (
            ("check", r.certify, (raw, c.pins[0])),
            ("inspect", r.inspect, (raw, c.pins[0], proof)),
        ):
            key = c.option[2:].replace("-", "_")
            for bad in (False, 1.0, "1", -1, c.ceiling + 1):
                rejection(
                    core.Rejection,
                    "limit",
                    func,
                    *args,
                    context=(c.name, cmd, c.ceiling),
                    **{key: bad},
                )
            for pin in (True, BAD.encode(), BAD + "\n"):
                rejection(
                    core.Rejection, "pin", func, raw, pin, *args[2:], context=(c.name, cmd, pin)
                )
            for n in (0, c.cost - 1):
                p, calls, _ = traced(tmp_path, c, cmd, c.option, str(n))
                reason = "gate_budget" if c == PORTS else "work"
                refused(p, (c.name, cmd, n), reason, "budget_exhausted")
                assert not calls, (c.name, cmd, n, calls)
            for n in (c.cost, c.ceiling):
                success(run(tmp_path, *c.args(tmp_path, cmd, c.option, str(n))), c, cmd)
    raw = json.loads(outputs[PORTS][0])
    h = raw["body"]["operations"]["H"]
    h["gates"].extend([["H", 4]] * 2)
    h["gate_sha256"] = sha(encode(h["gates"]))
    alt = seal(raw)
    ports = import_module("port_checks.reader")
    assert json.loads(ports.certify(alt, sha(alt), max_gates=145))["body"]["gate_visits"] == 145
    rejection(
        core.Rejection,
        "gate_budget",
        ports.certify,
        alt,
        sha(alt),
        max_gates=144,
        status="budget_exhausted",
    )
    h["gates"] = [["H", 4]] * 129
    alt = seal(raw)
    rejection(
        core.Rejection, "table_limit", ports.certify, alt, sha(alt), status="budget_exhausted"
    )


def lie(c, raw):
    obj = json.loads(raw)
    b = obj["body"]
    if c == PORTS:
        op = b["operations"]["encode"]
        op["gates"][:0] = [["S", 0], ["S", 0]]
        op["gate_sha256"] = sha(encode(op["gates"]))
    elif c == MAGIC:
        b["claims"]["paths"][0]["m_ready"] -= 1
    else:
        b["truth"][0]["branches"][0]["probability"] = [1, 3]
    return seal(obj)


def test_resealed_claims(tmp_path, outputs):
    for c, (raw, proof) in outputs.items():

        def check(
            label, reason, status="malformed", *, candidate=raw, inspection=None, replayed=False
        ):
            put(tmp_path, c, candidate, inspection if inspection is not None else proof)
            cmd = "check" if inspection is None else "inspect"
            proc, calls, _ = traced(tmp_path, c, cmd, pin=sha(candidate))
            refused(proc, (c.name, cmd, label), reason, status)
            last, n = {
                PORTS: ("port_checks.reader.verify", 1 if reason == "logical_sign" else 5),
                ZZ: ("measurement_checks.amplitudes.cross_check", 11),
                MAGIC: ("magic_checks.ledger.replay", 1),
                XX: ("four_site_checks.branches._pure", 1008),
            }[c]
            assert calls.get(last) == n if replayed else not calls, (
                c.name,
                cmd,
                label,
                (status, reason),
                calls,
            )

        obj = json.loads(raw)
        obj["body"]["extra"] = True
        check("extra", "body", candidate=seal(obj))
        check(
            "schema",
            "schema",
            "malformed" if c.modern else "unsupported",
            candidate=seal(dict(obj, schema=False)),
        )
        for key, value in (("status", "changed"), ("candidate", BAD)):
            fake = json.loads(proof)
            fake["body"][key] = value
            if key == "candidate" and c == XX:
                check(key, "binding", inspection=seal(fake))
            else:
                check(
                    key,
                    "inspection_mismatch",
                    "invalid_candidate",
                    inspection=seal(fake),
                    replayed=True,
                )
        false = lie(c, raw)
        reason = {PORTS: "logical_sign", MAGIC: "m_ready"}.get(c, "truth_table")
        check("lie", reason, "invalid_candidate", candidate=false, replayed=True)
        if c == XX:
            check("old proof", "binding", candidate=false, inspection=proof)
            fake = json.loads(proof)
            fake["body"]["candidate"] = sha(false)
            proof = seal(fake)
        check(
            "linked", reason, "invalid_candidate", candidate=false, inspection=proof, replayed=True
        )
        if c != PORTS:
            obj = json.loads(raw)
            if c == MAGIC:
                obj["body"]["claims"]["ideal"][0]["p_s"] = [1, 0]
            else:
                obj["body"]["truth"][0]["branches"][0]["probability"] = [1, 0]
            check(
                "zero denominator",
                {ZZ: "truth_table", MAGIC: "p_s", XX: "probability"}[c],
                "invalid_candidate" if c == ZZ else "malformed",
                candidate=seal(obj),
                replayed=c == ZZ,
            )


def test_isolated_calls(tmp_path, outputs):
    for c, pushes in zip(CASES, (56, 65, 100, 305), strict=True):
        put(tmp_path, c, *outputs[c])
        for cmd in ("check", "inspect"):
            p, calls, order = traced(tmp_path, c, cmd)
            success(p, c, cmd)
            label = (c.name, cmd, "accepted", calls, order)
            assert calls.get("port_checks.reader._push") == pushes, label
            if c == XX:
                assert calls.get("four_site_checks.branches._amplitudes") == 256, label
                assert calls.get("measurement_checks.amplitudes._moment") == 69552, label
                assert order[:2] == [
                    "qeclang.catalog.references.build_reference",
                    "four_site_checks.branches.replay",
                ], label
                assert "port_checks.reader.verify" not in calls, label
            else:
                assert calls.get("port_checks.reader.verify") == 5, label
                assert order[:3] == [
                    "port_checks.reader." + k for k in ("_feedback", "_frame", "verify")
                ], label
                if c != PORTS:
                    assert calls.get("measurement_checks.amplitudes.cross_check") == 11, label
                if c == MAGIC:
                    assert order[-2:] == [
                        "magic_checks.injection.replay",
                        "magic_checks.ledger.replay",
                    ], label
            bad, calls, _ = traced(tmp_path, c, cmd, pin=BAD)
            refused(bad, (c.name, cmd), "binding")
            assert not calls, (c.name, cmd, "bad pin", ("malformed", "binding"), calls)


# Arm only on the first real write to fd 1. Notify a waiting reader when
# the progress loop resumes after EINTR. Never replace the writer.
ALARM = r"""
import os,runpy,signal,sys
mode,*sys.argv=sys.argv[1:]
writes=0
def handler(*_):
    if mode=="timeout":raise TimeoutError
def watch(f,e,arg):
    global writes
    if e=="c_call" and arg is os.write and f.f_locals.get("fd")==1:
        writes+=1
        if writes==1:signal.setitimer(signal.ITIMER_REAL,.12)
        elif writes==2 and mode!="timeout":os.write(int(mode),b"!")
signal.signal(signal.SIGALRM,handler)
sys.setprofile(watch)
runpy.run_path(sys.argv[0],run_name="__main__")
"""
LINUX = pytest.mark.skipif(sys.platform != "linux", reason="Linux pipe and file limits")


@LINUX
def test_pipe_failures(tmp_path, outputs):
    import fcntl

    for c in CASES:
        put(tmp_path, c, *outputs[c])
        for cmd in OPS:
            args = c.args(tmp_path, cmd)
            for mode in ("broken", "timeout", "nonblocking"):
                r, w = os.pipe()
                try:
                    if mode == "broken":
                        os.close(r)
                    else:
                        cap = fcntl.fcntl(w, fcntl.F_GETPIPE_SZ)
                        assert os.write(w, b"x" * cap) == cap
                        os.set_blocking(w, mode == "timeout")
                    prefix = ["-c", ALARM, mode] if mode == "timeout" else []
                    p = run(tmp_path, *prefix, *args, stdout=w)
                    expected = (
                        diagnostic("interrupted", "timeout")
                        if mode == "timeout" and c.modern
                        else diagnostic("delivery", "output_io")
                    )
                    assert (p.returncode, p.stderr) == (1, expected), (c.name, cmd, mode)
                    if mode != "broken":
                        assert os.read(r, cap) == b"x" * cap
                finally:
                    os.close(w)
                    if mode != "broken":
                        os.close(r)
        # Close the descriptor after interpreter startup, before opening any files.
        close = """import os,sys,runpy
os.close(int(sys.argv.pop(1)))
del sys.argv[0]
runpy.run_path(sys.argv[0],run_name="__main__")
"""
        p = run(tmp_path, "-c", close, "1", *c.args(tmp_path, "export"))
        refused(p, c.name, "delivery", "output_io")
        p = run(tmp_path, "-c", close, "2", *c.args(tmp_path, "check", pin=BAD))
        assert (p.returncode, p.stdout, p.stderr) == (1, b"", b""), c.name
        quota = """import resource,sys,runpy
n=int(sys.argv.pop(1))
resource.setrlimit(resource.RLIMIT_FSIZE,(n,n))
del sys.argv[0]
runpy.run_path(sys.argv[0],run_name="__main__")
"""
        for cmd, data in zip(OPS, (*outputs[c], c.receipt()), strict=True):
            target = tmp_path / "fragment"
            with target.open("wb") as f:
                p = run(tmp_path, "-c", quota, str(len(data) - 1), *c.args(tmp_path, cmd), stdout=f)
            assert (p.returncode, p.stderr) == (1, diagnostic("delivery", "output_io")), (
                c.name,
                cmd,
            )
            assert target.read_bytes() == data[:-1], (c.name, cmd)


@LINUX
def test_short_write(tmp_path, outputs):
    import fcntl
    import select
    import time

    raw, proof = outputs[PORTS]
    put(tmp_path, PORTS, raw, proof)
    args = PORTS.args(tmp_path, "check")
    for resume in (False, True):
        r, w = os.pipe()
        notice, notify = os.pipe()
        try:
            fcntl.fcntl(w, fcntl.F_SETPIPE_SZ, 4096)
            cap = fcntl.fcntl(w, fcntl.F_GETPIPE_SZ)
            assert 0 < cap < len(proof), (cap, len(proof))
            mode = str(notify) if resume else "timeout"
            with subprocess.Popen(
                [sys.executable, "-IBS", "-c", ALARM, mode, *args],
                cwd=tmp_path,
                stdout=w,
                stderr=subprocess.PIPE,
                pass_fds=(notify,),
            ) as p:
                end = time.monotonic() + 20

                def ready(fd):
                    assert select.select([fd], [], [], max(0, end - time.monotonic()))[0], mode

                try:
                    if resume:
                        ready(notice)
                        assert os.read(notice, 1) == b"!"
                    else:
                        ready(p.stderr)
                    data = b""
                    while len(data) < (len(proof) if resume else cap):
                        ready(r)
                        data += os.read(r, len(proof))
                    err = p.communicate(timeout=max(0, end - time.monotonic()))[1]
                finally:
                    if p.poll() is None:
                        p.kill()
                os.set_blocking(r, False)
                with pytest.raises(BlockingIOError):
                    os.read(r, 1)
                assert (p.returncode, data, err) == (
                    (0, proof, b"")
                    if resume
                    else (1, proof[:cap], diagnostic("delivery", "output_io"))
                )
        finally:
            for fd in r, w, notice, notify:
                os.close(fd)
    fifo = tmp_path / "wait"
    os.mkfifo(fifo)
    wait = [args[0], "check", fifo, *args[3:]]
    alarm = """import sys,signal,runpy
def stop(*_):raise TimeoutError
def watch(e,a):
    if e=='open' and a[0]==sys.argv[2]:signal.setitimer(signal.ITIMER_REAL,.1)
del sys.argv[0]
signal.signal(signal.SIGALRM,stop)
sys.addaudithook(watch)
runpy.run_path(sys.argv[0],run_name="__main__")
"""
    refused(run(tmp_path, "-c", alarm, *wait), "input alarm", "interrupted", "timeout")
    with subprocess.Popen(
        [sys.executable, "-IBS", *wait],
        cwd=tmp_path,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ) as p:
        try:
            with pytest.raises(subprocess.TimeoutExpired):
                p.wait(timeout=0.5)
        finally:
            if p.poll() is None:
                p.kill()
        assert p.communicate(timeout=20) == (b"", b"") and p.returncode == -signal.SIGKILL
