"""Adversarial transport evidence, physical known-state controls and offline delivery."""

from hashlib import sha256
from importlib import import_module
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]


def encode(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":")).encode()


def seal(data):
    obj = {k: data[k] for k in ("schema", "body")}
    return encode({**obj, "sha256": sha256(encode(obj)).hexdigest()})


@pytest.fixture(scope="module")
def api():
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        yield tuple(
            import_module("mobile_checks." + s) for s in ("contract", "reader", "candidate")
        )
    finally:
        sys.path.pop(0)


@pytest.fixture(scope="module")
def source(api):
    if pytest.importorskip("stim").__version__ != "1.16.0":
        pytest.skip("real sequential source generation needs Stim 1.16.0")
    pytest.importorskip("numpy")
    return import_module("memory_checks.producer").produce


@pytest.fixture(scope="module")
def small(api, source):
    c, _, candidate = api
    args = ("aod1", "steane", "x", 1, 31, encode(c.profile("aod1")), source("steane", "x", 1))
    return args, candidate.produce(*args)


@pytest.mark.parametrize(
    "resource,key,value,why",
    [
        ("pair_max", "source", "scenario", "resource_pair_max"),
        ("measurement_latency", "unit", "ns", "unit_"),
        ("capacity", "value", True, "resource_capacity"),
        ("transport", "required", 1, "required"),
        ("transport", "coverage", "omitted", "unmodeled"),
        ("omitted", "required", True, "unmodeled"),
        ("aod_axes", "value", [2, 2], "resource_aod_axes"),
        ("noise_ref", "value", "calibration", "resource_noise_ref"),
        ("unsupported", "value", [], "resource_unsupported"),
    ],
)
def test_profile_constraints(api, resource, key, value, why):
    c, _, _ = api
    p = c.profile("aod1")
    p["resources"][resource][key] = value
    with pytest.raises(c.Rejection, match=why):
        c._load("aod1", encode(p))


def test_closed_profile_and_geometry(api):
    c, _, _ = api
    p = c.profile("aod10")
    r = c._load("aod10", encode(p))
    assert len(set(map(tuple, r["sites"]))) == 261
    assert r["sites"][255] == [45, 45]
    assert [u for u, _ in r["sites"][256:260]] == [21, 23, 33, 35]
    assert r["sites"][-1] == [21, -15] and r["flight_ratio"] == 10
    p["schema"] = "other"
    with pytest.raises(c.Rejection, match="profile_version"):
        c._load("aod10", encode(p))
    p = c.profile("aod10")
    p["resources"]["junction"] = {}
    with pytest.raises(c.Rejection, match="extra_resource"):
        c._load("aod10", encode(p))
    del p["resources"]["junction"], p["resources"]["locks"]
    with pytest.raises(c.Rejection, match="missing_locks"):
        c._load("aod10", encode(p))


def test_first_transfer_and_accounting(api, small):
    _, reader, _ = api
    args, program = small
    result = reader.inspect(*args, program)
    first = json.loads(program)["body"]["plan"]["rounds"][0]
    # Trap 12 at (36,0) travels via x=37, y=54 to (21,60).
    # Legs 1,54,16,6 cost 1+5+2+1 flight units plus two handoffs.
    assert first[2] == [2, 22, "MOVE", [12, 256], ["transfer", "aod-x", "aod-y", "lane"], 37]
    assert first[3][:4] == [22, 40, "MOVE", [5, 257]]
    assert first[4][:4] == [40, 42, "CX", [256, 257]]
    k = result["costs"]
    assert k["move"] == 4 * 24 + 2 * 13 and k["transfers"] == 244
    assert k["program_slots"] == k["transport_slots"] + 6 + 13 + 24 * 2 + 13 * 3
    assert k["idle_site_slots"] == 12 * k["extraction_slots_total"] - 24 * 2
    assert result["record_to_cell"] == list(range(12, -1, -1))


@pytest.mark.parametrize(
    "index,column,value,reason",
    [
        (2, 3, [12, 5], "capacity"),
        (2, 3, [12, 261], "site"),
        (2, 3, [True, 256], "integer"),
        (2, 3, [12, 12], "same_site"),
        (2, 3, [12, 15], "transport_arc"),
        (2, 3, [0, 256], "path_collision"),
        (2, 5, 33, "path_collision"),
        (2, 5, 47, "track"),
        (2, 5, 36, "track"),
        (2, 2, "JUMP", "operation"),
        (2, 1, 21, "transport_duration"),
        (2, 0, True, "integer"),
        (2, 1, 2, "interval"),
        (2, 0, 3, "gap"),
        (2, 4, ["aod-x", "aod-y", "lane"], "resource_locks"),
        (2, 4, ["transfer", "aod-x", "aod-x", "lane"], "resource_locks"),
        (3, 0, 2, "overlap"),
        (3, 3, [5, 256], "capacity"),
        (4, 0, 39, "overlap"),
        (4, 3, [257, 256], "ordered_pair"),
        (4, 3, [256, 7], "interaction_range"),
        (4, 3, [256, 258], "empty_trap"),
        (4, 1, 41, "gate_duration"),
        (4, 4, ["rydberg"], "resource_locks"),
        (5, 3, [257, 15], "home_arc"),
        (0, 3, [11], "logical_operation"),
    ],
)
def test_resealed_event(api, small, index, column, value, reason):
    c, reader, _ = api
    args, raw = small
    doc = json.loads(raw)
    doc["body"]["plan"]["rounds"][0][index][column] = value
    with pytest.raises(c.Rejection, match=reason):
        reader.inspect(*args, seal(doc))


@pytest.mark.parametrize(
    "fault,reason",
    [
        ("layout", "initial_map"),
        ("swap", "capacity"),
        ("write", "write_address"),
        ("clock", "latency"),
        ("readout", "return_home"),
        ("frame", "observables"),
        ("detector", "detectors"),
        ("binding", "binding"),
        ("final", "final_map"),
        ("missing", "cost_fields"),
        ("forged", "cost_mismatch"),
        ("bool", "cost_mismatch"),
        ("overlap", "overlap"),
        ("source", "source"),
        ("clock_bool", "compiler_seconds"),
        ("infeasible", "status"),
        ("deadline", "deadline"),
        ("verdict", "body"),
        ("zone", "gate_zone"),
        ("version", "version"),
        ("e4", "source"),
        ("lock", "resource_locks"),
    ],
)
def test_hostile_trace(api, small, fault, reason):
    c, reader, _ = api
    args, raw = small
    d = json.loads(raw)
    b = d["body"]
    p = b["plan"]
    first = p["rounds"][0]
    m = next(e for e in first if e[2] == "M")
    if fault == "layout":
        p["initial_map"].reverse()
    elif fault == "swap":
        p["initial_map"][0] = p["initial_map"][1]
    elif fault == "write":
        m[5] -= 1
    elif fault == "clock":
        m[6] -= 1
    elif fault == "readout":
        p["readout"].pop()
    elif fault == "frame":
        p["observables"].clear()
    elif fault == "detector":
        p["detectors"][0] = [0]
    elif fault == "binding":
        b["request"]["logical_frame"] = "0" * 64
    elif fault == "final":
        p["final_map"].reverse()
    elif fault == "missing":
        del p["costs"]["move"]
    elif fault == "forged":
        p["costs"]["distance_um"] -= 1
    elif fault == "bool":
        p["costs"]["swap"] = False
    elif fault == "overlap":
        first.insert(3, [2, 22, "MOVE", [256, 12], first[2][4], 37])
    elif fault == "source":
        args = (*args[:2], "z", *args[3:])
    elif fault == "clock_bool":
        b["compiler_seconds"] = False
    elif fault == "infeasible":
        b["status"] = "infeasible"
    elif fault == "deadline":
        b["compiler_seconds"] = 60
    elif fault == "verdict":
        b["checked"] = True
    elif fault == "zone":
        m[3] = [11]
    elif fault == "version":
        d["schema"] = "future"
    elif fault == "e4":
        e4 = json.loads(args[-1])
        e4["body"]["ir"]["observables"] = []
        args = (*args[:-1], seal(e4))
    elif fault == "lock":
        first[3][4].append("lane")
    with pytest.raises(c.Rejection, match=reason):
        reader.inspect(*args, seal(d))


def test_failure_limits(api, small):
    c, reader, candidate = api
    args, raw = small
    n = reader.inspect(*args, raw)["events"]
    assert reader.inspect(*args, raw, max_events=n)["status"] == "checked"
    with pytest.raises(c.Rejection, match="events") as err:
        reader.inspect(*args, raw, max_events=n - 1)
    assert err.value.status == "budget_exhausted"
    for kw, why in [({"max_events": n - 1}, "budget_exhausted"), ({"seconds": 0}, "timeout")]:
        refused = candidate.produce(*args, **kw)
        result = reader.inspect(*args, refused)
        assert result["status"] == why and result["costs"] is result["final_map"] is None
        doc = json.loads(refused)
        doc["body"]["plan"] = {}
        with pytest.raises(c.Rejection, match="partial"):
            reader.inspect(*args, seal(doc))
    for bad, why in [
        (raw + b"\n", "noncanonical"),
        (raw[:-1], "invalid_json"),
        (raw.replace(b'"swap":0', b'"swap":0,"swap":0'), "invalid_json"),
        (raw.replace(b'"swap":0', b'"swap":1'), "digest"),
        (b"[NaN]", "invalid_json"),
        (b" " * 8_000_001, "json_limit"),
        (b"[" * 17, "json_limit"),
    ]:
        with pytest.raises(c.Rejection, match=why):
            reader.inspect(*args, bad)
    for i, value, why in [
        (0, "aod10", "profile_binding"),
        (3, True, "rounds"),
        (4, True, "seed"),
        (4, 37, "binding"),
    ]:
        with pytest.raises(c.Rejection, match=why):
            reader.inspect(*args[:i], value, *args[i + 1 :], raw)


def cli(*args, stdout=subprocess.PIPE):
    return subprocess.run(
        [sys.executable, "-I", "-B", "-S", ROOT / "scripts/mobile_memory.py", *args],
        stderr=subprocess.PIPE,
        stdout=stdout,
        cwd=ROOT,
        timeout=30,
    )


def test_isolated_delivery(small, tmp_path):
    args, raw = small
    paths = [tmp_path / name for name in ("hardware", "known", "program")]
    for p, blob in zip(paths, (*args[-2:], raw), strict=True):
        p.write_bytes(blob)
    cmd = ("inspect", *map(str, args[:5]), *paths)
    ok = cli(*cmd)
    assert ok.returncode == 0 and json.loads(ok.stdout)["ideal_parities"] == 10
    paths[-1].write_bytes(raw[:-1])
    for response in (cli(*cmd), cli("candidate", "private-marker" * 500)):
        assert response.returncode and not response.stdout and len(response.stderr) <= 128
        assert (
            str(tmp_path).encode() not in response.stderr
            and b"private-marker" not in response.stderr
        )
        assert json.loads(response.stderr)["status"] == "malformed"


@pytest.mark.skipif(os.name != "posix", reason="requires a POSIX pipe")
def test_broken_delivery():
    r, w = os.pipe()
    os.close(r)
    with os.fdopen(w, "wb") as stream:
        result = cli("profile", "aod1", stdout=stream)
    assert result.returncode == 1 and json.loads(result.stderr)["status"] == "output_io"


def _noiseless(stim, raw, plan, mobile):
    """Initialize actual physical sites and run native ideal gates, independently of replay."""
    ir = json.loads(raw)["body"]["ir"]
    home = plan["initial_map"]
    init = []
    for x, z, phase in ir["preparation"]:
        assert phase == 0 and not x & z
        g = stim.PauliString(len(home))
        for j in range(ir["n_data"]):
            if (x | z) >> j & 1:
                g[home[j]] = "X" if x >> j & 1 else "Z"
        init.append(g)
    circuit = stim.Tableau.from_stabilizers(init, allow_underconstrained=True).to_circuit()
    order = {}
    for block in [*plan["rounds"], plan["readout"]]:
        for event in block:
            if mobile:
                _, _, gate, sites, _, *extra = event
            else:
                _, gate, *extra = event
                k = 2 if gate in ("SWAP", "CX") else 1
                sites, extra = extra[:k], extra[k:]
            if gate == "M":
                order[extra[0]] = circuit.num_measurements
            if mobile and gate == "CX":
                circuit.append("H", [sites[1]])
                circuit.append("CZ", sites)
                circuit.append("H", [sites[1]])
            else:
                circuit.append("SWAP" if gate == "MOVE" else gate, sites)
    for key in ("detectors", "observables"):
        for i, row in enumerate(plan[key]):
            targets = [stim.target_rec(order[j] - circuit.num_measurements) for j in row]
            if key == "detectors":
                circuit.append("DETECTOR", targets)
            else:
                circuit.append("OBSERVABLE_INCLUDE", targets, i)
    # Raw measurement parity is checked directly, including absolute signs.
    shots = circuit.compile_sampler(seed=17).sample(32)
    for row in plan["detectors"] + plan["observables"]:
        assert not (shots[:, [order[j] for j in row]].sum(axis=1) % 2).any()


@pytest.mark.parametrize("basis", ["x", "z"])
@pytest.mark.parametrize("t", [1, 3])
def test_shared_ideal(api, source, basis, t):
    import stim
    from static_checks import candidate as grid_candidate, reader as grid_reader

    c, reader, candidate = api
    e4 = source("steane", basis, t)
    bindings = []
    for name in ("grid16", "aod1", "aod10"):
        p = encode(c.static.profile(name) if name == "grid16" else c.profile(name))
        args = (name, "steane", basis, t, 31, p, e4)
        if name == "grid16" and t == 3:
            raw = grid_candidate.produce("steane", basis, 31, p, e4)
            result = grid_reader.inspect("steane", basis, 31, p, raw, e4)
            with pytest.raises(c.Rejection, match="use_static_driver"):
                candidate.produce(*args)
        else:
            raw = candidate.produce(*args)
            result = reader.inspect(*args, raw)
        assert result["status"] == "checked" and result["ideal_parities"] == 6 * t + 4
        assert len(result["costs"]["inter_round_waits"]) == t - 1
        bindings.append(
            (result["request"]["e4"], result["request"]["logical_frame"], result["record_to_cell"])
        )
        _noiseless(stim, e4, json.loads(raw)["body"]["plan"], name != "grid16")
    assert bindings[0] == bindings[1] == bindings[2]


def test_external_track_and_spectator(api, small):
    c, reader, _ = api
    args, raw = small
    doc = json.loads(raw)
    b = doc["body"]
    b["producer"] = {"name": "alternate", "version": "1"}
    p = b["plan"]
    first = p["rounds"][0]
    # Left instead of right rail on just one flight. 14 and 16 um
    # consume the same two flight units. A refund of two um is required.
    first[2][-1] = 35
    p["costs"]["distance_um"] -= 2
    alt = reader.inspect(*args, seal(doc))
    assert alt["costs"]["distance_um"] == 7518
    # A third atom in the illuminated zone, 10 um clear of the second
    # member of the pair, still violates the single-pair pulse policy.
    first.insert(4, [40, 58, "MOVE", [11, 258], first[2][4], 34])
    first[5][:2] = [58, 60]
    with pytest.raises(c.Rejection, match="illuminated_spectator"):
        reader.inspect(*args, seal(doc))


@pytest.mark.parametrize("code,k", [("target", 30), ("a2", 28)])
def test_retained_rows_and_transport(api, source, code, k):
    c, reader, candidate = api
    args = ("aod10", code, "z", 3, 43, encode(c.profile("aod10")), source(code, "z", 3))
    raw = candidate.produce(*args)
    r = reader.inspect(*args, raw)
    assert r["ideal_parities"] == 441 + k
    assert r["request"]["e4"] == sha256(args[-1]).hexdigest()
    assert sorted(r["final_map"]) == list(range(252))
    assert r["record_to_cell"] == list(reversed(range(504)))
    costs = r["costs"]
    assert costs["peak_sites"] == 252 and costs["swap"] == 0
    assert costs["cx"] == 3780 and costs["move"] == 4 * 3780 + 2 * 504
    assert costs["program_slots"] == costs["transport_slots"] + 378 * 2 + 504 * 3 + 3780 * 2
    # Every non-CX time slot has exactly one active atom, including the
    # returns between rounds. Each CX consumes one extra atom for two slots.
    assert costs["idle_site_slots"] == 251 * costs["extraction_slots_total"] - 7560
    doc = json.loads(raw)
    doc["body"]["plan"]["rounds"][1][0][0] -= 1
    with pytest.raises(c.Rejection, match="overlap"):
        reader.inspect(*args, seal(doc))
