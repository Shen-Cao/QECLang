"""Scalar lifts, external logical pairs and the independent distance reader."""

from copy import deepcopy
from importlib import metadata
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

import pytest

from qeclang.algebra import BinaryMatrix
from qeclang.catalog.references import build_reference
from qeclang.codes import CSSCode
from qeclang.constructions.products import bicycle
from qeclang.evidence import canonical_bytes, digest
from qeclang.evidence.scalar_gb import expand_gb, scalar_gb, verify_gb
from qeclang.interop import qldpc_050 as bridge
from qeclang.interop.qldpc_candidates import (
    _logical_rows,
    export_candidates,
    ordered_css,
    read_candidates,
)
from qeclang.symbolic import GroupAlgebraElement


def literal(name):
    return ordered_css(bridge.packed(build_reference(name)), source=name)


SMALL = scalar_gb(3, [0, 1], [0, 1], source="six")
ASYMMETRIC = scalar_gb(7, [0, 1, 3], [0, 2], source="fourteen")
STEANE = literal("steane")
THREE = {"lower": 3, "upper": 3, "exact": 3}
SRC = Path(__file__).resolve().parents[1] / "src"


@pytest.mark.parametrize(
    "expr,first",
    [
        (SMALL, [[0, 1, 3, 5], [0, 1, 3, 5]]),
        (ASYMMETRIC, [[0, 1, 3, 7, 12], [0, 2, 7, 11, 13]]),
    ],
)
def test_all_rows_and_bicycle_convention(expr, first):
    expansion = expand_gb(expr)
    css = verify_gb(expr, canonical_bytes(expansion))
    assert [expansion["rows"][s][0]["columns"] for s in "xz"] == first
    order = expr["order"]
    a, b = (
        GroupAlgebraElement.from_terms((order,), ((t,) for t in expr[key])) for key in ("a", "b")
    )
    assert css == bridge.packed(bicycle(a, b.involution()))
    assert css != bridge.packed(bicycle(a, b))
    for s in "xz":
        for i in range(order):
            damaged = deepcopy(expansion)
            damaged["css"]["h" + s][i] ^= 1
            with pytest.raises(ValueError):
                verify_gb(expr, damaged)
            damaged = deepcopy(expansion)
            damaged["rows"][s][i]["site"] = (i + 1) % order
            with pytest.raises(ValueError):
                verify_gb(expr, damaged)
    if order == 7:
        with pytest.raises(ValueError, match="n must"):
            export_candidates(expr, stage="S2")
    else:
        assert css == bridge.packed(build_reference("bicycle_cyclic_3"))
        wrong = expand_gb(scalar_gb(3, [0, 1], [0, 2], source="six"))
        assert [wrong["rows"][s][0]["columns"] for s in "xz"] == [[0, 1, 3, 4], [0, 2, 3, 5]]
        wrong["expression"] = expr
        with pytest.raises(ValueError):
            verify_gb(expr, wrong)


@pytest.mark.parametrize(
    "order,a",
    [
        (2, []),
        (5, []),
        (63, []),
        (3.0, []),
        (3, [True]),
        (3, [3]),
        (3, [-1]),
        (3, [1] * 7),
        (7, [[1]]),
    ],
)
def test_bad_domain(order, a):
    with pytest.raises(ValueError):
        scalar_gb(order, a, [], source="pin")


def test_raw_terms_survive_specialization():
    expr = scalar_gb(3, [2, 1, 2, 0], [0, 1], source="six")
    expansion = expand_gb(expr)
    assert expansion["specialized"]["a"] == [0, 1]
    assert verify_gb(expr, expansion) == expand_gb(SMALL)["css"]
    with pytest.raises(ValueError):
        verify_gb(SMALL, expansion)
    empty = scalar_gb(3, [], [1, 1], source="empty")
    assert verify_gb(empty, expand_gb(empty)) == dict(n=6, hx=[0] * 3, hz=[0] * 3)


def refused(bundle, source=STEANE, stage="S2", status="verification_failed", **kwargs):
    result = read_candidates(bundle, source=source, stage=stage, **kwargs)
    assert result["status"] == status, result
    assert result["predicates"] == result["checks"] == {}


@pytest.mark.parametrize(
    "payload",
    [
        b"\xff",
        b'{"schema":1,"schema":2}',
        b'{"x":NaN}',
        b"[" * 13 + b"]" * 13,
        b" " * 65537,
        None,
        [],
    ],
)
def test_wire_refusal(payload):
    refused(payload)


@pytest.mark.parametrize(
    "src,status",
    [
        (literal("empty"), "unsupported"),
        (literal("bell_redundant"), "unsupported"),
        (ordered_css(dict(n=2, hx=[1], hz=[1]), source="broken"), "invalid_input"),
    ],
)
def test_nonfinite_obligations(src, status):
    refused(export_candidates(src, stage="S2"), src, status=status)


def assert_failed_export(packet, status):
    assert packet == dict(
        schema="qeclang.qldpc.candidates.v1",
        source=STEANE,
        expansion=None,
        stage="S2",
        timeout_ms=60000,
        status=status,
    )
    offline(packet, STEANE, "S2", dict(status=status, predicates={}, checks={}, reported={}))


def cold_export(directory, *, no_site):
    program = """
from importlib.util import find_spec
import json, sys
from pathlib import Path
sys.path[:0] = sys.argv[1:]
from qeclang.interop.qldpc_candidates import export_candidates
if sys.flags.no_site:
    assert find_spec("qldpc") is None
else:
    assert Path(find_spec("numpy").origin).is_relative_to(sys.argv[2])
print(json.dumps(export_candidates(sys.stdin.buffer.read(), stage="S2")))
"""
    args = [sys.executable, "-I", "-B"]
    if no_site:
        args.append("-S")
    output = subprocess.check_output(
        [*args, "-c", program, str(SRC), str(directory)], input=canonical_bytes(STEANE)
    )
    return json.loads(output)


def test_preflight_and_missing_release(tmp_path):
    refused(export_candidates(STEANE, stage="S2", timeout_ms=0), status="timeout")
    with pytest.raises(ValueError):
        ordered_css(dict(n=13, hx=[], hz=[]), source="outside")
    with pytest.raises(ValueError):
        export_candidates(STEANE, stage="S3")
    with pytest.raises(ValueError):
        export_candidates(STEANE, stage="S0", timeout_ms=True)
    try:
        installed = metadata.version("qldpc")
    except metadata.PackageNotFoundError:
        expected = "dependency_missing"
    else:
        if type(installed) is not str or not installed.strip():
            expected = "backend_error"
        elif installed != bridge.VERSION:
            expected = "version_mismatch"
        else:
            expected = "completed"
    packet = export_candidates(STEANE, stage="S2")
    if expected == "completed":
        assert packet["status"] == expected
    else:
        assert_failed_export(packet, expected)

    # No distribution, then readable metadata but no importable module.
    assert_failed_export(cold_export(tmp_path, no_site=True), "dependency_missing")
    info = tmp_path / f"qldpc-{bridge.VERSION}.dist-info"
    info.mkdir()
    (info / "METADATA").write_text(f"Name: qldpc\nVersion: {bridge.VERSION}\n")
    assert_failed_export(cold_export(tmp_path, no_site=True), "dependency_missing")


@pytest.mark.skipif(sys.platform != "linux", reason="requires a Linux NumPy shared object")
def test_unreadable_native_extension(deps):
    # Each attempt uses a fresh interpreter so a cached module cannot hide the fault.
    numpy = Path(deps[1].__file__).parent
    with TemporaryDirectory() as folder:
        root = Path(folder)
        for name in ("numpy", "numpy.libs"):
            src = numpy.parent / name
            if src.exists():
                shutil.copytree(src, root / name, ignore=shutil.ignore_patterns("__pycache__"))
        (extension,) = (root / "numpy/linalg").glob("_umath_linalg*.so")
        control = cold_export(root, no_site=False)
        assert control["status"] == "completed"
        mode = extension.stat().st_mode
        try:
            extension.chmod(0)
            try:
                extension.read_bytes()
            except PermissionError:
                pass
            else:
                pytest.skip("requires an unprivileged process enforcing file permissions")
            failed = cold_export(root, no_site=False)
        finally:
            extension.chmod(mode)
        assert cold_export(root, no_site=False) == control
        assert_failed_export(failed, "backend_error")


@pytest.fixture(scope="module")
def deps():
    try:
        if metadata.version("qldpc") == bridge.VERSION:
            return bridge.dependencies()
    except metadata.PackageNotFoundError:
        pass
    pytest.skip("requires the isolated qldpc 0.5.0 exporter")


@pytest.fixture(scope="module")
def packages(deps):
    return {stage: export_candidates(STEANE, stage=stage) for stage in ("S0", "S1", "S2")}


def test_actual_candidate_buffers(deps):
    _, np, gf = deps
    code = build_reference("steane")
    obj = bridge.to_qldpc(code)
    raw = obj.get_logical_ops(recompute=True)
    rows = _logical_rows(raw, 1, 7, deps)
    for s in "xz":
        v = obj.get_logical_ops(s.upper())
        assert rows[s] == [sum(int(bit) << i for i, bit in enumerate(v[0]))]
    assert not raw.flags.writeable
    bad = gf.GF2.Zeros((2, 14), dtype=np.uint16)
    bad.view(np.ndarray)[0, 1] = 256
    mixed = raw.copy()
    mixed[0, 7] = 1
    for array in (bad, mixed, raw[:, :7], raw[:1], raw.view(np.ndarray), gf.GF(4).Zeros(raw.shape)):
        with pytest.raises(ValueError):
            _logical_rows(array, 1, 7, deps)


def test_order_seven_only_roundtrip(deps):
    css = verify_gb(ASYMMETRIC, expand_gb(ASYMMETRIC))
    code = CSSCode(*(BinaryMatrix(css[key], 14) for key in ("hx", "hz")))
    assert bridge.packed(bridge.from_qldpc(bridge.to_qldpc(code))) == css


@pytest.mark.parametrize(
    "pin,x,z",
    [
        (SMALL, 2, 2),
        (literal("hgp_open_2_3"), 3, 2),
        (literal("free_2"), 1, 1),
        (literal("steane_redundant"), 3, 3),
    ],
)
def test_readback(deps, pin, x, z):
    data = export_candidates(pin, stage="S2")
    result = read_candidates(data, source=pin, stage="S2")
    assert result["status"] == "checked"
    assert result["reported"] == {"x": x, "z": z}
    assert [result["predicates"][k]["exact"] for k in ("x", "z", "full")] == [x, z, min(x, z)]
    call = data["nodes"]["pair"]["call"]
    for s in "xz":
        assert call["rows"][s][call["selected"][s]].bit_count() == min(
            map(int.bit_count, call["rows"][s])
        )
    offline(data, pin, "S2", result)


def offline(data, pin, stage, expected):
    program = """
import sys,json
sys.path.insert(0,sys.argv[1])
from qeclang.interop.qldpc_candidates import read_candidates
result=read_candidates(sys.stdin.buffer.read(),source=sys.argv[2],stage=sys.argv[3])
assert not set(sys.modules).intersection(('qldpc','numpy','scipy','galois','numba','stim','cvxpy'))
print(json.dumps(result))
"""
    p = subprocess.run(
        [
            sys.executable,
            "-I",
            "-B",
            "-S",
            "-c",
            program,
            str(SRC),
            canonical_bytes(pin).decode(),
            stage,
        ],
        input=canonical_bytes(data),
        check=True,
        stdout=subprocess.PIPE,
    )
    assert json.loads(p.stdout) == expected


@pytest.mark.parametrize(
    "boundary,occurrence",
    [
        ("plan", 1),
        ("dependencies", 1),
        ("version", 1),
        ("to_qldpc", 1),
        ("get_distance_if_known", 1),
        ("get_distance_exact", 1),
        ("get_distance_if_known", 2),
        ("to_qldpc", 3),  # The pair node follows the two scalar nodes.
        ("get_logical_ops", 1),
    ],
)
def test_expiry_at_call_boundary(packages, boundary, occurrence):
    # Warm the actual solver before timing. Delay one completed call by a
    # full budget, so the next dispatch is unambiguously past the deadline.
    assert packages["S2"]["status"] == "completed"
    timeout_ms = 400
    calls = []
    expired = False
    late = []

    def trace(frame, event, arg):
        nonlocal expired
        if (
            event not in ("call", "return")
            or frame.f_back.f_globals is not export_candidates.__globals__
        ):
            return
        name = frame.f_code.co_name
        if name not in {
            "plan",
            "dependencies",
            "version",
            "to_qldpc",
            "get_distance_if_known",
            "get_distance_exact",
            "get_logical_ops",
            "_logical_rows",
            "from_qldpc",
            "produce",
        }:
            return
        if event == "call":
            calls.append(name)
            if expired:
                late.append(name)
        elif name == boundary and calls.count(name) == occurrence:
            time.sleep(timeout_ms / 1000 + 0.01)
            expired = True

    previous = sys.getprofile()
    sys.setprofile(trace)
    try:
        packet = export_candidates(STEANE, stage="S2", timeout_ms=timeout_ms)
    finally:
        sys.setprofile(previous)
    assert expired, calls
    assert not late
    assert packet["status"] == "timeout" and "nodes" not in packet
    refused(packet, status="timeout")


def test_metadata_io_failure_is_a_data_only_error(deps):
    pytest.importorskip("resource")
    # Restrict descriptors only in a child with a known installed distribution.
    program = """
import json, resource, sys
from importlib.metadata import version
sys.path.insert(0, sys.argv[1])
from qeclang.interop.qldpc_candidates import export_candidates
source = sys.stdin.buffer.read()
assert version("qldpc") == sys.argv[2]
limits = resource.getrlimit(resource.RLIMIT_NOFILE)
try:
    resource.setrlimit(resource.RLIMIT_NOFILE, (3, limits[1]))
    packet = export_candidates(source, stage="S2")
finally:
    resource.setrlimit(resource.RLIMIT_NOFILE, limits)
print(json.dumps(packet))
"""
    child = subprocess.run(
        [sys.executable, "-I", "-B", "-c", program, str(SRC), bridge.VERSION],
        input=canonical_bytes(STEANE),
        stdout=subprocess.PIPE,
        check=True,
    )
    packet = json.loads(child.stdout)
    assert packet == dict(
        schema="qeclang.qldpc.candidates.v1",
        source=STEANE,
        expansion=None,
        stage="S2",
        timeout_ms=60000,
        status="backend_error",
    )
    offline(
        packet, STEANE, "S2", dict(status="backend_error", predicates={}, checks={}, reported={})
    )


@pytest.mark.filterwarnings(
    "ignore:Implicit None on return values is deprecated:DeprecationWarning:importlib.metadata"
)
@pytest.mark.parametrize(
    "package,point",
    [
        ("numpy", "environment"),
        ("numba", "environment"),
        ("galois", "environment"),
        ("qldpc", "environment"),
        ("qldpc", "dependencies"),
        ("qldpc", "to_qldpc"),
        ("qldpc", "from_qldpc"),
        ("qldpc", "after_x"),
        ("qldpc", "after_copy"),
    ],
)
def test_unreadable_metadata(packages, tmp_path, package, point):
    # Only the private metadata copy changes. Import the real modules and
    # warm the solver before observing the individual bridge reads.
    assert packages["S2"]["status"] == "completed"
    info = metadata.distribution(package)
    leaf = tmp_path / f"{package}-{info.version}.dist-info" / "METADATA"
    leaf.parent.mkdir()
    leaf.write_text(info.read_text("METADATA"), encoding="utf-8")
    denied = False
    completed = []
    late = []

    def observe(frame, event, result):
        nonlocal denied
        name = frame.f_code.co_name
        reading = frame.f_code is metadata.version.__code__
        if denied and reading and event == "return":
            # Restore access immediately. A retry would obscure this failure.
            leaf.chmod(0o600)
        if event == "return" and result is not None:
            if name == "_foreign":
                completed.append(result["request"]["node"])
            elif name == "_logical_rows":
                completed.append("copy")
        if event != "call":
            return
        if denied:
            if reading or name in {
                "get_distance_if_known",
                "get_distance_exact",
                "get_logical_ops",
                "to_qldpc",
                "from_qldpc",
                "_import_checks",
                "produce",
            }:
                late.append(name)
            return
        if not reading or frame.f_locals["distribution_name"] != package:
            return
        parent = frame.f_back
        if parent.f_code is bridge.dependencies.__code__:
            site = parent.f_back.f_code.co_name
            if site == "export_candidates":
                site = "dependencies"
        else:
            site = "environment"
        if (
            site == point
            or (point == "after_x" and completed == ["scalar_x"])
            or (point == "after_copy" and "copy" in completed)
        ):
            leaf.chmod(0)
            denied = True

    previous = sys.getprofile()
    sys.path.insert(0, str(tmp_path))
    try:
        assert metadata.version(package) == info.version
        leaf.chmod(0)
        try:
            leaf.read_bytes()
        except PermissionError:
            pass
        else:
            pytest.skip("requires an unprivileged process enforcing file permissions")
        leaf.chmod(0o600)
        sys.setprofile(observe)
        packet = export_candidates(STEANE, stage="S2")
    finally:
        sys.setprofile(previous)
        sys.path.remove(str(tmp_path))
        leaf.chmod(0o600)
    assert denied
    assert packet == dict(
        schema="qeclang.qldpc.candidates.v1",
        source=STEANE,
        expansion=None,
        stage="S2",
        timeout_ms=60000,
        status="backend_error",
    )
    assert not late
    offline(
        packet, STEANE, "S2", dict(status="backend_error", predicates={}, checks={}, reported={})
    )


def test_steane_three_verdicts(packages):
    assert len({digest(p["nodes"]["x"]["request"]) for p in packages.values()}) == 1
    expected = {
        "S0": {},
        "S1": {"x": {"upper": 3, "lower": 1}},
        "S2": dict.fromkeys(("x", "z", "full"), THREE),
    }
    for stage, data in packages.items():
        report = read_candidates(data, source=STEANE, stage=stage)
        assert report["predicates"] == expected[stage]
        assert report["status"] == ("observed" if stage == "S0" else "checked")
        assert report["reported"]["x"] == 3
        if stage != "S0":
            assert data["nodes"]["pair"]["record"]["producer"]["method"] == "get_logical_ops"
            assert "x logical, dual, pairing and weight" in report["checks"]["pair"]["verified"]
        offline(data, STEANE, stage, report)
    refused(packages["S2"], max_work=257, status="budget_exhausted")
    assert (
        read_candidates(packages["S2"], source=STEANE, stage="S2", max_work=258)["status"]
        == "checked"
    )


def rehash(record):
    record["edge"][1] = digest(record["artifact"])


@pytest.mark.parametrize(
    "damage",
    [
        "package",
        "inspection",
        "node",
        "request",
        "sector",
        "swap",
        "source",
        "row",
        "column",
        "dual",
        "even",
        "bit",
        "weight",
        "field",
        "index",
        "omitted",
        "cache",
        "scalar_proof",
        "version",
        "timeout",
        "zero_time",
        "wrong_target",
        "forged_layers",
        "shape",
        "other_case",
    ],
)
def test_atomic_rejection(packages, damage):
    data = deepcopy(packages["S2"])
    nodes = data["nodes"]
    pair = nodes["pair"]
    r = pair["record"]
    proof = r["artifact"]["proofs"]["x"]
    call = pair["call"]
    if damage == "package":
        data["schema"] = "qeclang.qldpc.steane.v1"
    elif damage == "inspection":
        r["inspection"] = {"status": "checked"}
    elif damage == "node":
        nodes["pair"] = deepcopy(packages["S1"]["nodes"]["pair"])
    elif damage == "request":
        pair["request"]["limits"]["candidates"] = 3
    elif damage == "sector":
        proof["sector"] = "z"
    elif damage == "swap":
        nodes["x"], nodes["z"] = nodes["z"], nodes["x"]
    elif damage == "source":
        data["source"]["source"] = "different"
    elif damage == "row":
        r["artifact"]["target"]["hx"].reverse()
    elif damage == "column":
        r["artifact"]["target"]["hz"] = [int(f"{v:07b}"[::-1], 2) for v in [85, 102, 120]]
    elif damage == "dual":
        del proof["dual"]
    elif damage == "even":
        proof["dual"] = call["rows"]["z"][0] = 85
    elif damage == "bit":
        proof["word"] ^= 1
        proof["weight"] = proof["word"].bit_count()
        call["rows"]["x"][0] = proof["word"]
    elif damage == "weight":
        proof["weight"] += 1
    elif damage == "field":
        call["field"] = "GF(4)"
    elif damage == "index":
        call["selected"]["x"] = 1
    elif damage == "omitted":
        del r["artifact"]["proofs"]["x"]
    elif damage == "cache":
        nodes["x"]["call"]["before"] = 3
        nodes["x"]["record"]["producer"]["cache"] = True
    elif damage == "scalar_proof":
        nodes["x"]["record"]["artifact"]["proofs"] = {"x": proof}
        rehash(nodes["x"]["record"])
    elif damage == "version":
        data["environment"]["qldpc"] = "0.5.1"
    elif damage == "timeout":
        nodes["local"]["record"]["status"] = "timeout"
    elif damage == "zero_time":
        data["timeout_ms"] = 0
    elif damage == "wrong_target":
        call["rows"]["x"][0] = 7
    elif damage == "forged_layers":
        proof["layers"] = [7, 21]
    elif damage == "shape":
        call["shape"] = [1, 7]
    else:
        refused(data, STEANE | {"source": "other"})
        return
    rehash(r)
    refused(data)


@pytest.mark.parametrize(
    "damage", ["order", "seed", "action", "blocks", "site", "last", "raw", "reverse"]
)
def test_reject_mapping(deps, damage):
    data = export_candidates(SMALL, stage="S2")
    e = data["expansion"]
    if damage == "order":
        e["expression"]["order"] = 7
    elif damage == "seed":
        e["specialized"]["b"] = [0, 2]
    elif damage == "action":
        e["expression"]["involution"] = "identity"
    elif damage == "blocks":
        e["expression"]["blocks"].reverse()
    elif damage == "site":
        e["columns"].reverse()
    elif damage == "last":
        e["rows"]["z"][-1]["columns"].reverse()
    elif damage == "raw":
        e["css"]["hx"].reverse()
    else:
        data = export_candidates(SMALL | {"b": [0, 2]}, stage="S2")
    refused(data, SMALL)


def test_conflict_only_against_checked_facts(packages):
    for stage, package in packages.items():
        data = deepcopy(package)
        x = data["nodes"]["x"]
        x["call"]["after"] = 2
        x["record"]["reported"]["x"] = dict(lower=2, upper=2, exact=2)
        result = read_candidates(data, source=STEANE, stage=stage)
        assert result["reported"]["x"] == 2
        assert result["status"] == dict(S0="observed", S1="checked", S2="quarantined")[stage]
        if stage == "S2":
            assert result["independent_bounds"]["x"] == THREE
        assert result["predicates"] == ({"x": {"lower": 1, "upper": 3}} if stage == "S1" else {})


@pytest.mark.parametrize("damage", ["last", "count"])
def test_missing_exclusion_is_not_an_exact_value(packages, damage):
    data = deepcopy(packages["S2"])
    local = data["nodes"]["local"]["record"]
    layers = local["artifact"]["proofs"]["x"]["layers"]
    if damage == "last":
        layers.pop()
    else:
        layers[1] -= 1
    rehash(local)
    result = read_candidates(data, source=STEANE, stage="S2")
    assert result["status"] == "partial"
    assert result["predicates"] == {"x": {"upper": 3}, "z": THREE, "full": {"upper": 3}}


def test_valid_heavier_witness_keeps_an_interval(packages):
    data = deepcopy(packages["S2"])
    pair = data["nodes"]["pair"]
    pair["call"]["rows"]["x"] = [127]
    pair["record"]["artifact"]["proofs"]["x"].update(word=127, weight=7)
    pair["record"]["artifact"]["proofs"]["z"]["dual"] = 127
    rehash(pair["record"])
    local = data["nodes"]["local"]["record"]
    for key in ("word", "dual", "weight"):
        del local["artifact"]["proofs"]["x"][key]
    rehash(local)
    r = read_candidates(data, source=STEANE, stage="S2")
    assert r["status"] == "partial"
    assert r["predicates"] == {"x": {"lower": 3, "upper": 7}, "z": THREE, "full": THREE}


def test_false_complete_layer_rejected(deps):
    data = export_candidates(SMALL, stage="S2")
    local = data["nodes"]["local"]["record"]
    p = local["artifact"]["proofs"]["x"]
    for k in ("word", "dual", "weight"):
        del p[k]
    p["layers"] = [6, 15]
    rehash(local)
    refused(data, SMALL)
