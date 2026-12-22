"""Ordered 0.5.0 bridge, isolated comparison and offline evidence reader."""

from dataclasses import asdict
from importlib import metadata, util
import json
import os
import time
from pathlib import Path
import subprocess
import sys

import pytest

from qeclang.algebra import BinaryMatrix
from qeclang.catalog.references import build_reference
from qeclang.codes import CSSCode, same_css_presentation
from qeclang.evidence import canonical_bytes, digest, produce
from qeclang.interop import qldpc_050 as bridge
from qeclang.interop import qldpc_evidence as portable
from qeclang.interop.qldpc import QldpcInteropError

_script = Path(__file__).resolve().parents[1] / "scripts" / "compare_qldpc_050.py"
_spec = util.spec_from_file_location("comparison050", _script)
campaign = util.module_from_spec(_spec)
_spec.loader.exec_module(campaign)


def _version():
    try:
        return metadata.version("qldpc")
    except metadata.PackageNotFoundError:
        return None


@pytest.fixture(scope="module")
def deps():
    if _version() != bridge.VERSION:
        pytest.skip("requires isolated qldpc==0.5.0")
    return bridge.dependencies()


def _request(name, kind):
    code = build_reference(name)
    return dict(
        case=name, kind=kind, source=digest(bridge.packed(code)), limits=asdict(bridge.Limits())
    )


def test_profile_and_preflight():
    assert len(campaign.CASES) == 14 and "toric_3" in campaign.CASES
    assert sum(c.expected_k > 0 for c in campaign.CASES.values()) == 12
    assert len(campaign.FAMILIES) == 4
    code = build_reference("steane")
    assert bridge.plan(code)["candidates"] == {"x": 8, "z": 8}
    for limits in [
        bridge.Limits(max_axis=6),
        bridge.Limits(max_elements=50),
        bridge.Limits(max_bytes=50),
        bridge.Limits(max_candidates=7),
    ]:
        row = campaign.compare("steane", limits=limits)
        assert row["status"] == "budget_exhausted" and row["attempts"] == 0
        with pytest.raises(bridge.BudgetExceeded):
            bridge.observe(code, "x", limits=limits)
    with pytest.raises(ValueError):
        bridge.Limits(max_elements=True)
    with pytest.raises(ValueError):
        bridge.observe(code, "both")
    with pytest.raises(ValueError):
        campaign.worker(_request("steane", "same") | {"source": "0" * 64})


@pytest.mark.parametrize("name", campaign.CASES)
def test_ordered_direct_and_native(deps, name):
    request = _request(name, "same")
    code, limits, budget = campaign._task(request)
    external = bridge.to_qldpc(code, limits=limits)
    assert type(external) is deps[0].codes.CSSCode
    assert same_css_presentation(bridge.from_qldpc(external), code)
    result = campaign.worker(request)["result"]
    native = campaign._check(code, result, budget, campaign.CASES[name])
    assert set(native) == {"x", "z"}
    if name == "hgp_open_2_3":
        assert [(native[s]["lower_bound"], native[s]["upper_bound"]) for s in "xz"] == [
            (3, 3),
            (2, 2),
        ]
        result["adapter"]["z"]["pair"].pop("x")
        with pytest.raises(QldpcInteropError):
            campaign._check(code, result, budget, campaign.CASES[name])


@pytest.mark.parametrize("name", campaign.FAMILIES)
def test_construction_relations(deps, name):
    request = _request(name, "family")
    code, limits, _ = campaign._task(request)
    try:
        result = campaign.worker(request)["result"]
    except TypeError as error:
        if (
            metadata.version("galois") == "0.5.1"
            and name in ("hgp_open_2_3", "toric_2")
            and "numpy.ndarray" in str(error)
            and "galois.GF(2" in str(error)
        ):
            pytest.xfail(f"unsupported constructor environment: {error}")
        raise
    relation = campaign._relation(code, result, limits, name)
    assert relation["permutation"] == list(range(code.n))
    assert relation["identical"] == (name != "steane")
    if name == "hgp_open_2_3":
        target = result["target"]
        other = dict(target, hx=target["hz"], hz=target["hx"])
        reverse = dict(
            target, **{s: [int(f"{r:08b}"[::-1], 2) for r in target[s]] for s in ("hx", "hz")}
        )
        for changed in (other, reverse):
            with pytest.raises(ValueError):
                campaign._relation(code, result | {"target": changed}, limits, name)


def test_cache_contamination_and_fresh_sectors(deps):
    code = build_reference("hgp_open_2_3")
    q = deps[0]
    original = bridge.to_qldpc(code)
    tainted = q.codes.CSSCode(original.matrix_x, original.matrix_z, promise_equal_distance_xz=True)
    assert tainted.get_distance_exact("X", method="brute_force", cutoff=0) == 3
    known = tainted.get_distance_if_known("Z")
    assert known == 3
    wrong = tainted.get_distance_exact("Z", method="brute_force", cutoff=0)
    assert wrong == 3
    hint = bridge.classify(code, wrong, method="brute_force", cutoff=0, known=known, generic=True)
    assert hint["guarantee"] == "unverified_hint" and hint["resolved"] == "unknown"
    imported = bridge.from_qldpc(tainted)
    seen = []
    previous = sys.getprofile()

    def trace(frame, event, arg):
        if event == "call" and frame.f_code is q.codes.CSSCode.get_distance_exact.__code__:
            seen.append(frame.f_locals.copy())

    try:
        sys.setprofile(trace)
        pair = [bridge.observe(imported, s) for s in "xz"]
    finally:
        sys.setprofile(previous)
    assert [v["value"] for v in pair] == [3, 2]
    assert [v["before"] for v in pair] == [None, None]
    assert len(seen) == 2 and seen[0]["self"] is not seen[1]["self"]
    assert all(c["method"] == "brute_force" and c["cutoff"] == 0 for c in seen)
    assert all(type(c["self"]) is q.codes.CSSCode for c in seen)


def test_real_worker_readback_and_quarantine_inputs(deps):
    row = campaign.compare("steane_redundant")
    assert row["status"] == "matched" and row["attempts"] == 1
    result = row["foreign"]["result"]
    case = campaign.CASES[row["request"]["case"]]
    code = build_reference(case.id)
    for key in ("direct", "adapter"):
        observation = result[key]["x"]
        assert observation["retained"] == row["input"]
        for field, wrong in [
            ("sector", "z"),
            ("before", 3),
            ("retained", row["input"] | {"hx": row["input"]["hx"][:-1]}),
            ("value", 1),
        ]:
            bad = result | {key: result[key] | {"x": observation | {field: wrong}}}
            with pytest.raises(ValueError):
                campaign._check(code, bad, row["budget"], case)
    for times in ([0] * 6, [1] * 6):
        bad = result | {"timing_ns": result["timing_ns"] | {"adapter": times}}
        with pytest.raises(ValueError):
            campaign._check(code, bad, row["budget"], case)


def test_cutoff_formula_and_bound(deps):
    code = build_reference("hgp_open_2_3")
    for cutoff in (0, 1, 2, 3, 8):
        ext = bridge.to_qldpc(code)
        value = ext.get_distance_exact("X", method="brute_force", cutoff=cutoff)
        item = bridge.classify(
            code, value, method="brute_force", cutoff=cutoff, generic=True, known=None
        )
        expected = "producer_upper" if cutoff > 1 and value <= cutoff else "producer_exact"
        assert item["guarantee"] == expected
    assert (
        bridge.classify(code, 3, method="auto", cutoff=0, generic=True, known=None)["resolved"]
        == "unknown"
    )
    for trials, cutoff in [(0, 0), (1, 8)]:
        ext = bridge.to_qldpc(code)
        value = ext.get_distance_bound(trials, "X", cutoff=cutoff, backend="decoder")
        assert value == code.n
        result = bridge.classify(
            code, value, method="decoder", cutoff=cutoff, known=None, generic=True, trials=trials
        )
        assert result["guarantee"] == "estimate" and result["actual_trials"] is None
    special = deps[0].codes.SteaneCode()
    d = special.get_distance_exact("X", method="brute_force", cutoff=0)
    assert (
        bridge.classify(
            bridge.from_qldpc(special), d, method="brute_force", cutoff=0, known=None, generic=False
        )["guarantee"]
        == "unverified_hint"
    )


@pytest.mark.parametrize(
    "n,x,z", [(0, [0, 0], []), (3, [], []), (4, [0, 3, 3], [12, 0, 12]), (1, [], [0])]
)
def test_retained_axes_and_owned_copy(deps, n, x, z):
    code = CSSCode(BinaryMatrix(x, n), BinaryMatrix(z, n))
    ext = bridge.to_qldpc(code)
    copied = bridge.from_qldpc(ext)
    assert not ext.matrix_x.flags.writeable
    assert not ext.matrix_z.flags.writeable
    ext._code_x._matrix = deps[2].GF2.Zeros((2, n))
    assert copied.hx.rows == tuple(x) and copied.hz.rows == tuple(z) and copied.n == n


def test_raw_validation_and_byte_limits(deps):
    q, np, gf = deps
    source = build_reference("steane")
    for value in [256, -1, 2]:
        ext = bridge.to_qldpc(source)
        data = gf.GF2.Zeros((3, 7), dtype=np.int16)
        data.view(np.ndarray)[0, 0] = value
        ext._code_x._matrix = data
        with pytest.raises(bridge.BudgetExceeded):
            bridge.from_qldpc(ext, limits=bridge.Limits(max_bytes=101))
        with pytest.raises(QldpcInteropError, match="nonbinary"):
            bridge.from_qldpc(ext)
    for matrix in (gf.GF(4).Zeros((3, 7)), gf.GF2.Zeros((3, 8)), np.zeros((3, 7), dtype=float)):
        ext = bridge.to_qldpc(source)
        ext._code_z._matrix = matrix
        with pytest.raises(QldpcInteropError):
            bridge.from_qldpc(ext)
    zeros = np.zeros((1, 1), dtype=np.uint8)
    with pytest.raises(ValueError, match="commute"):
        q.codes.CSSCode(zeros + 1, zeros + 1, is_subsystem_code=False)
    invalid = q.codes.CSSCode(zeros + 1, zeros + 1)
    invalid._is_subsystem_code = False
    for ext in (
        q.codes.CSSCode(zeros, zeros, field=4),
        q.codes.CSSCode(zeros, zeros, is_subsystem_code=True),
        invalid,
    ):
        with pytest.raises(ValueError):
            bridge.from_qldpc(ext)
    for key in ("signs_x", "phase", "gauge_dimension", "_gauge_ops"):
        ext = bridge.to_qldpc(source)
        setattr(ext, key, 1)
        with pytest.raises(QldpcInteropError):
            bridge.from_qldpc(ext)


def test_sentinels(deps):
    import stim
    from qldpc.circuits.certification.fault_distance import get_fault_distance

    circuit = stim.Circuit(
        "R 0\nX_ERROR(0.1) 0\nM 0\nDETECTOR rec[-1]\nOBSERVABLE_INCLUDE(0) rec[-1]"
    )
    sentinel = get_fault_distance(circuit, method="brute_force")
    assert sentinel is deps[0].codes.NO_DISTANCE
    code = build_reference("empty")
    params = dict(method="brute_force", cutoff=0, known=None, generic=True)
    assert (
        bridge.classify(code, sentinel, metric="fault", **params)["guarantee"]
        == "no_undetected_flip_in_model"
    )
    result = bridge.classify(code, sentinel, **params)
    assert result["guarantee"] == "no_logicals" and result["value"] is None
    for invalid in [sentinel, float("nan"), float("inf"), 0, True, 8, 3.0]:
        with pytest.raises(ValueError):
            bridge.classify(build_reference("steane"), invalid, **params)
    with pytest.raises(ValueError):
        bridge.classify(code, float("nan"), **params)


def test_real_worker_limits_and_invalid_messages():
    for payload, expected in [
        ("print('{')", "invalid_response"),
        ("print('a'*70000)", "response_too_large"),
        ('print(\'{"status":"completed"}\')', "invalid_response"),
        ('print(\'{"status":"timeout","reason":"a","reason":"b"}\')', "invalid_response"),
        ("raise SystemExit(9)", "backend_error"),
    ]:
        result = campaign._receive([sys.executable, "-c", payload], 5000)
        assert result["status"] == expected and "result" not in result
    row = campaign.compare("steane", timeout_ms=1)
    assert row["status"] == "timeout" and row["attempts"] == 1 and "native" not in row


def test_release_guard():
    if _version() == bridge.VERSION:
        with pytest.raises(QldpcInteropError):
            portable.export_steane("S0", version="0.4.1")
    else:
        expected = "version_mismatch" if _version() else "dependency_missing"
        row = campaign.compare("steane")
        assert row["status"] == expected and row["attempts"] == 1 and "native" not in row
    with pytest.raises(ValueError):
        portable.export_steane("S0", version="0.5.1")


def test_no_site_worker_and_imports():
    root = Path(__file__).resolve().parents[1]
    program = """
import sys
from qeclang.interop import qldpc_evidence
from scripts.compare_qldpc_050 import compare
row = compare("steane")
assert row["status"] == "dependency_missing", row
assert not set(sys.modules).intersection(("qldpc","galois","numpy","scipy","stim"))
"""

    subprocess.run(
        [sys.executable, "-S", "-B", "-c", program],
        cwd=root,
        check=True,
        env=dict(os.environ, PYTHONPATH=str(root / "src")),
    )


@pytest.fixture
def release():
    version = _version()
    if version not in portable.VERSIONS:
        pytest.skip("requires one pinned exporter")
    return version


@pytest.mark.parametrize("stage", portable.STAGES)
def test_offline_stages(release, stage):
    data = portable.export_steane(stage, version=release)
    raw = canonical_bytes(data)
    params = dict(stage=stage, version=release)
    report = portable.read_steane(raw, **params)
    exact = {"lower": 3, "upper": 3, "exact": 3}
    expected = {
        "S0": {},
        "S1": {"x": {"lower": 1, "upper": 3}},
        "S2": {k: exact for k in ("x", "z", "full")},
    }
    assert report["reported"] == ({"x": 3, "z": 3} if stage == "S2" else {"x": 3})
    assert report["predicates"] == expected[stage]
    assert report["status"] == ("observed" if stage == "S0" else "checked")
    assert portable.read_steane(raw, **params, max_work=0)["status"] == "budget_exhausted"
    if stage == "S0":
        scalar = data["nodes"]["x"]
        assert not scalar["record"]["artifact"]["proofs"]
        assert scalar["request"]["limits"]["witness_candidates"] >= 254
        scalar["record"] = produce(scalar["request"])
        assert scalar["record"]["artifact"]["proofs"]["x"]["word"] == 7
        assert portable.read_steane(data, **params)["status"] == "verification_failed"
    if stage == "S1":
        proof = data["nodes"]["local"]["record"]["artifact"]["proofs"]["x"]
        assert proof["word"] == proof["dual"] == 7
    if stage == "S2":
        low = portable.read_steane(raw, **params, max_work=256)
        assert low["status"] == "budget_exhausted" and low["predicates"] == {}
    program = """
import sys
sys.path.insert(0,sys.argv[1])
from qeclang.interop.qldpc_evidence import read_steane
from qeclang.evidence import canonical_bytes
result=read_steane(sys.stdin.buffer.read(),stage=sys.argv[2],version=sys.argv[3])
assert not set(sys.modules).intersection(("qldpc","galois","numpy","scipy","stim"))
sys.stdout.buffer.write(canonical_bytes(result))
"""
    src = Path(__file__).resolve().parents[1] / "src"
    checked = subprocess.run(
        [sys.executable, "-I", "-B", "-S", "-c", program, str(src), stage, release],
        input=raw,
        stdout=subprocess.PIPE,
        check=True,
    )
    assert checked.stdout == canonical_bytes(report)


@pytest.mark.parametrize(
    "damage",
    ["origin", "producer", "dual", "sector", "cached", "inspection", "version", "layer", "scalar"],
)
def test_refusal_and_conflicts(release, damage):
    data = portable.export_steane("S2", version=release)
    local = data["nodes"]["local"]["record"]
    x = data["nodes"]["x"]
    proof = local["artifact"]["proofs"]["x"]
    if damage == "origin":
        x["request"]["source"] = "0" * 64
    elif damage == "producer":
        local["producer"]["name"] = "qldpc"
    elif damage == "dual":
        del proof["dual"]
    elif damage == "sector":
        data["nodes"]["z"] = x
    elif damage == "cached":
        x["call"]["before"] = 3
    elif damage == "inspection":
        data["inspection"] = {"status": "checked"}
    elif damage == "version":
        data["version"] = "0.5.1"
    elif damage == "layer":
        proof["layers"].pop()
    elif damage == "scalar":
        x["call"]["value"] = x["call"]["after"] = 2
        x["record"]["reported"]["x"] = dict(exact=2, upper=2, lower=2)
    local["edge"][1] = digest(local["artifact"])
    report = portable.read_steane(data, stage="S2", version=release)
    if damage == "scalar":
        assert report["status"] == "quarantined" and report["predicates"] == {}
        assert report["independent_bounds"]["x"]["exact"] == 3 and report["reported"]["x"] == 2
    elif damage == "layer":
        assert report["status"] == "partial"
        assert report["predicates"]["x"] == report["predicates"]["full"] == {"upper": 3}
    else:
        assert report["status"] == "verification_failed" and report["predicates"] == {}


@pytest.mark.parametrize("cached", [False, True])
def test_auto_bound_is_not_an_exact_call(deps, cached):
    q = deps[0]
    code = CSSCode(BinaryMatrix([7], 3), BinaryMatrix([3], 3))
    # The singleton at column 2 commutes with Hz, outside the X stabilizer.
    assert code.hz.matvec(4) == 0 and not code.hx.contains(4)
    foreign = bridge.to_qldpc(code)
    decoder = q.decoders.bp_osd(error_channel=[0.3, 0.3, 1e-8])
    if cached:
        assert foreign.get_distance_bound(1, "X", backend="decoder", decoder=decoder, cutoff=0) == 2
    known = foreign.get_distance_if_known("X")
    previous = foreign._get_distance_bound_if_known(q.objects.Pauli.X)
    assert known is None and previous == (2 if cached else None)
    trials = []

    def trace(frame, event, arg):
        if event == "call" and frame.f_code.co_name == "_decode":
            trials.append(1)

    earlier = sys.getprofile()
    try:
        sys.setprofile(trace)
        value = foreign.get_distance_bound(None, "X", backend="auto", decoder=decoder, cutoff=0)
    finally:
        sys.setprofile(earlier)
    assert value == 2 and len(trials) == (0 if cached else 1)
    params = dict(method="auto", cutoff=0, generic=True, known=known, trials=None)
    ambiguous = bridge.classify(code, value, **params)
    assert ambiguous["guarantee"] == "estimate"
    assert ambiguous["cache_hit"] is None and ambiguous["actual_trials"] is None
    unknown = bridge.classify(code, value, entry="bound", **params)
    assert unknown["guarantee"] == "estimate" and unknown["known_bound"] == "unknown"
    assert unknown["actual_trials"] is None and unknown["cache_hit"] is None
    item = bridge.classify(
        code, value, entry="bound", known_bound=previous, actual_trials=len(trials), **params
    )
    assert item["guarantee"] == ("unverified_hint" if cached else "producer_upper")
    assert item["known"] is None and item["known_bound"] == previous
    assert item["cache_hit"] is cached and item["actual_trials"] == len(trials)
    assert item["resolved"] == "unknown" and item["entry"] == "bound"
    if cached:
        tied = bridge.classify(
            code,
            value,
            entry="bound",
            known_bound=previous,
            actual_trials=1,
            **(params | {"trials": 1}),
        )
        assert tied["cache_hit"] is None and tied["guarantee"] == "estimate"


def test_explicit_auto_exact_and_known_hit(deps):
    code = CSSCode(BinaryMatrix([7], 3), BinaryMatrix([3], 3))
    foreign = bridge.to_qldpc(code)
    for cached in (False, True):
        known = foreign.get_distance_if_known("X")
        d = foreign.get_distance_exact("X", method="auto", cutoff=0)
        assert d == 1
        item = bridge.classify(
            code, d, entry="exact", method="auto", cutoff=0, known=known, generic=True
        )
        assert item["guarantee"] == ("unverified_hint" if cached else "producer_exact")
        assert item["resolved"] == "unknown" and item["cache_hit"] is cached
        assert item["known"] == known and item["entry"] == "exact"


@pytest.mark.parametrize("sector", ["X", "Z"])
def test_auto_bound_initial_value(deps, sector):
    code = build_reference("hgp_open_2_3")
    raw = bridge.to_qldpc(code)
    value = raw.get_distance_bound(None, sector, backend="auto", cutoff=code.n)
    params = dict(method="auto", trials=None, cutoff=code.n, known=None, generic=True)
    assert value == code.n
    assert bridge.classify(code, value, **params)["guarantee"] == "estimate"
    item = bridge.classify(code, value, entry="bound", known_bound=None, **params)
    assert item["guarantee"] == "estimate" and item["actual_trials"] == 0
    assert item["cache_hit"] is False and item["resolved"] == "unknown"
    for args in (
        dict(entry="exact", trials=1),
        dict(entry="bound", trials=0, actual_trials=1),
        dict(entry="bound", trials=1, actual_trials=2),
        dict(entry="other"),
    ):
        with pytest.raises(ValueError):
            bridge.classify(code, value, **(params | args))


def test_axis_limit_import_and_export(deps):
    q, np, _ = deps
    foreign = q.codes.CSSCode(np.zeros((65, 1), dtype=np.uint8), np.zeros((0, 1), dtype=np.uint8))
    with pytest.raises(bridge.BudgetExceeded):
        bridge.from_qldpc(foreign)
    with pytest.raises(bridge.BudgetExceeded):
        bridge.to_qldpc(CSSCode(BinaryMatrix([0] * 65, 1), BinaryMatrix([], 1)))


def test_independent_map_budget(deps):
    limits = bridge.Limits(max_elements=51)
    row = campaign.compare("steane", "family", limits=limits)
    assert row["status"] == "verified_relation"
    short = campaign.compare("steane", "family", limits=limits, max_map_bits=371)
    assert short["status"] == "budget_exhausted" and short["attempts"] == 0
    assert "relation" not in short
    exact = campaign.compare("steane", "family", limits=limits, max_map_bits=372)
    assert exact["status"] == "verified_relation" and exact["max_map_bits"] == 372
    # A redundant fourth row in the response changes the production cost.
    result = exact["foreign"]["result"]
    result["target"]["hx"].append(0)
    with pytest.raises(bridge.BudgetExceeded):
        campaign._relation(
            build_reference("steane"), result, bridge.Limits(), "steane", max_map_bits=372
        )


@pytest.mark.parametrize("exit_code", [0, 7])
def test_private_worker_diagnostics(exit_code):
    marker = "/mock/private/path SECRET=synthetic-only"
    body = (
        f"import sys; print({marker!r},file=sys.stderr); sys.exit({exit_code})"
        if exit_code
        else f"print({json.dumps(dict(status='backend_error', reason=marker))!r})"
    )
    response = campaign._receive([sys.executable, "-S", "-c", body], 3000)
    assert response["status"] == "backend_error"
    assert "/mock/" not in str(response) and "SECRET" not in str(response)
    if exit_code:
        assert response["exit_code"] == exit_code


@pytest.mark.parametrize("timeout", ["0", "300001"])
def test_cli_rejects_invalid_timeout(timeout):
    proc = subprocess.run(
        [sys.executable, str(_script), "--timeout-ms", timeout], capture_output=True
    )
    assert proc.returncode == 2 and not proc.stdout
    assert b"usage:" in proc.stderr and b"Traceback" not in proc.stderr


@pytest.mark.parametrize(
    "payload", ["{}", "{", '{"case":[],"kind":"same","source":"","limits":{}}']
)
def test_invalid_worker_request(payload):
    proc = subprocess.run(
        [sys.executable, str(_script), "--worker", payload], capture_output=True, check=True
    )
    assert json.loads(proc.stdout)["status"] == "invalid_input"


def test_stderr_cannot_supply_a_success_response():
    message = json.dumps(dict(status="completed", request="x", result={}, versions={}))
    result = campaign._receive(
        [sys.executable, "-S", "-c", f"import sys;print({message!r},file=sys.stderr)"], 3000
    )
    assert result["status"] == "invalid_response"


@pytest.mark.skipif(not hasattr(os, "WNOWAIT"), reason="needs POSIX waitid")
def test_child_exits_late_while_parent_is_busy(tmp_path):
    # Close both streams, then wait for the parent to release us after its deadline.
    gate = tmp_path / "release"
    program = """
import os,sys,time
os.write(1,b'{"status":"completed","request":"x","result":{},"versions":{}}')
os.close(1)
os.close(2)
while not os.path.exists(sys.argv[1]):
    time.sleep(0.001)
os._exit(0)
"""
    observed = []

    def busy(frame, event, arg):
        if (
            event == "call"
            and frame.f_code is subprocess.Popen.wait.__code__
            and frame.f_locals["timeout"] is not None
            and not observed
        ):
            time.sleep(frame.f_locals["timeout"] + 0.01)
            gate.touch()
            # Observe termination without consuming the child's exit status.
            info = os.waitid(os.P_PID, frame.f_locals["self"].pid, os.WEXITED | os.WNOWAIT)
            observed.append(info.si_status)

    previous = sys.getprofile()
    try:
        sys.setprofile(busy)
        response = campaign._receive([sys.executable, "-I", "-S", "-c", program, str(gate)], 500)
    finally:
        sys.setprofile(previous)
    assert observed == [0]
    assert response["status"] == "timeout" and "result" not in response


@pytest.mark.parametrize("kind", ["same", "family"])
def test_host_paused_before_dispatch(deps, tmp_path, kind):
    # Run the original comparison module against a process emitting a valid saved reply.
    reply = campaign.worker(_request("steane", kind))
    emitter = tmp_path / "reply.py"
    emitter.write_text(f"print({json.dumps(reply)!r})")
    spec = util.spec_from_file_location("host", _script)
    spec.origin = str(emitter)
    host = util.module_from_spec(spec)
    spec.loader.exec_module(host)
    assert host.compare.__code__ == campaign.compare.__code__
    events = []

    def delay(frame, event, arg):
        if event == "return" and frame.f_code is host._receive.__code__:
            events.append(arg["status"])
            time.sleep(0.55)
        if event == "call" and frame.f_code in (host._check.__code__, host._relation.__code__):
            events.append("dispatched")

    previous = sys.getprofile()
    try:
        sys.setprofile(delay)
        row = host.compare("steane", kind, timeout_ms=500)
    finally:
        sys.setprofile(previous)
    assert events == ["completed"]
    assert row["status"] == row["foreign"]["status"] == "timeout"
    assert "result" not in row["foreign"] and "native" not in row and "relation" not in row
