"""Hand calculations and hostile imported static programs, including re-sealed mutations."""

from hashlib import sha256
from importlib import import_module
import json
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def api():
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        return tuple(
            import_module("static_checks." + s) for s in ("contract", "reader", "candidate")
        )
    finally:
        sys.path.pop(0)


def encode(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":")).encode()


def seal(data):
    record = {key: data[key] for key in ("schema", "body")}
    return encode({**record, "sha256": sha256(encode(record)).hexdigest()})


@pytest.fixture(scope="module")
def line(api):
    contract, _, candidate = api
    profile = encode(contract.profile("line3"))
    return profile, candidate.produce("zz", "z", 0, profile)


HAND = dict(
    initial_map=[0, 2, 1],
    final_map=[0, 2, 1],
    rounds=[[[0, "R", 1], [1, "CX", 0, 1], [3, "CX", 2, 1], [5, "M", 1, 0, 10]]],
    readout=[],
    detectors=[],
    observables=[],
    costs=dict(
        setup_slots=0,
        cycle_slots=[8],
        inter_round_waits=[],
        extraction_slots_total=8,
        cx=2,
        swap=0,
        move=0,
        peak_sites=3,
        idle_site_slots=12,
        readout_slots=0,
        output_ready=10,
    ),
)


def test_hand_calculation(api, line):
    _, reader, _ = api
    profile, program = line
    doc = json.loads(program)
    assert doc["body"]["plan"] == HAND
    doc["body"].update(producer=dict(name="hand", version="1.0"), plan=HAND)
    result = reader.inspect("zz", "z", 0, profile, seal(doc), max_events=4)
    assert result["costs"] == HAND["costs"]
    assert result["status"] == "checked" and result["ideal_parities"] == 1
    assert result["record_to_cell"] == [0] and result["final_map"] == [0, 2, 1]
    assert result["gates"] == dict(R=1, CX=2, M=1)


@pytest.mark.parametrize(
    "path,value,reason",
    [
        (("rounds", 0, 1), [1, "CX", 1, 0], "direction"),
        (("rounds", 0, 1), [1, "CX", 0, 2], "connectivity"),
        (("rounds", 0, 2, 0), 2, "overlap"),
        (("rounds", 0, 3, 0), 6, "gap"),
        (("rounds", 0, 3, 4), 8, "latency"),
        (("rounds", 0, 3, 3), 1, "address"),
        (("rounds", 0, 0, 2), 2, "single_target"),
        (("rounds", 0, 1, 2), 3, "site"),
        (("rounds", 0, 2, 2), 1, "occupancy"),
        (("rounds", 0, 2, 2), 0, "logical_operation"),
        (("rounds", 0, 0, 0), False, "integer"),
        (("rounds", 0, 1, 1), "MOVE", "gate"),
        (("rounds", 0, 1, 1), "SWAP", "reverse_arc"),
        (("rounds", 0), HAND["rounds"][0][:-1], "missing_operation"),
        (("rounds",), [], "rounds"),
        (("initial_map",), [1, 2, 0], "site_role"),
        (("initial_map",), [0, 0, 1], "capacity"),
        (("final_map",), [2, 0, 1], "final_map"),
        (("final_map",), [False, 2, 1], "site"),
        (("costs", "cx"), 1, "cost_mismatch"),
        (("costs", "move"), False, "cost_mismatch"),
        (("costs",), {"cx": 2}, "cost_fields"),
        (("observables",), [[0]], "observables"),
    ],
)
def test_bad_line_plan(api, line, path, value, reason):
    contract, reader, _ = api
    profile, program = line
    data = json.loads(program)
    field = data["body"]["plan"]
    for key in path[:-1]:
        field = field[key]
    field[path[-1]] = value
    with pytest.raises(contract.Rejection, match=reason):
        reader.inspect("zz", "z", 0, profile, seal(data))


@pytest.mark.parametrize(
    "resource,key,value,reason",
    [
        ("native", "unit", "us", "unit_native"),
        ("native", "source", "", "profile_native"),
        ("ancilla_sites", "value", [0], "profile_ancilla_sites"),
        ("capacity", "value", True, "profile_capacity"),
        ("motion", "value", "dynamic", "profile_motion"),
        ("noise_ref", "coverage", "omitted", "unmodeled"),
        ("transport", "required", True, "unmodeled"),
        ("resources", "required", 1, "required"),
        ("exclusive_groups", "value", [], "profile_exclusive"),
        ("directed_cx", "value", [[0, 1]], "profile_directed"),
    ],
)
def test_invalid_resources(api, line, resource, key, value, reason):
    contract, reader, _ = api
    profile, program = line
    p = json.loads(profile)
    p["resources"][resource][key] = value
    with pytest.raises(contract.Rejection, match=reason):
        reader.inspect("zz", "z", 0, encode(p), program)


def test_profile_closure(api, line):
    c, _, _ = api
    p = json.loads(line[0])
    p["schema"] += "2"
    with pytest.raises(c.Rejection, match="profile_version"):
        c.load_profile(encode(p))
    p = json.loads(line[0])
    p["resources"]["junctions"] = {}
    with pytest.raises(c.Rejection, match="extra_resource") as failure:
        c.load_profile(encode(p))
    assert failure.value.status == "unsupported"
    del p["resources"]["junctions"], p["resources"]["native"]
    with pytest.raises(c.Rejection, match="missing_native"):
        c.load_profile(encode(p))


def test_admission_and_binding(api, line):
    c, reader, _ = api
    profile, program = line
    for bad, reason in [
        (program + b"\n", "noncanonical"),
        (program[:-1], "invalid_json"),
        (program.replace(b'"cx":2', b'"cx":2,"cx":2'), "invalid_json"),
        (b'{"x":NaN}', "invalid_json"),
        (b"[" * 15, "json_limit"),
        (b" " * 8_000_001, "json_limit"),
        (program.replace(b'"cx":2', b'"cx":1'), "digest"),
    ]:
        with pytest.raises(c.Rejection, match=reason):
            reader.inspect("zz", "z", 0, profile, bad)
    for path, value, reason in [
        (("schema",), "next", "version"),
        (("body", "verdict"), "checked", "body"),
        (("body", "status"), "infeasible", "execution_status"),
        (("body", "request", "seed"), False, "request_binding"),
        (("body", "compiler_seconds"), True, "compiler_seconds"),
        (("body", "compiler_seconds"), 60, "deadline"),
        (("body", "event_limit"), False, "event_limit"),
    ]:
        data = json.loads(program)
        target = data
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = value
        with pytest.raises(c.Rejection, match=reason):
            reader.inspect("zz", "z", 0, profile, seal(data))


def test_limits_and_unknown_feasibility(api, line):
    c, reader, candidate = api
    profile, program = line
    for kwargs, status in [({"seconds": 0}, "timeout"), ({"max_events": 3}, "budget_exhausted")]:
        raw = candidate.produce("zz", "z", 0, profile, **kwargs)
        out = reader.inspect("zz", "z", 0, profile, raw)
        assert out["status"] == status and out["costs"] is out["final_map"] is None
        data = json.loads(raw)
        data["body"]["plan"] = HAND
        with pytest.raises(c.Rejection, match="partial_plan"):
            reader.inspect("zz", "z", 0, profile, seal(data))
    with pytest.raises(c.Rejection, match="events") as error:
        reader.inspect("zz", "z", 0, profile, program, max_events=3)
    assert error.value.status == "budget_exhausted"


def cli(*args):
    return subprocess.run(
        [sys.executable, "-I", "-B", "-S", ROOT / "scripts/static_memory.py", *args],
        capture_output=True,
        cwd=ROOT,
        timeout=45,
    )


def test_line_cli(line, tmp_path):
    p, trace = tmp_path / "profile", tmp_path / "trace"
    p.write_bytes(line[0])
    trace.write_bytes(line[1])
    cmd = ("inspect", "zz", "z", "0", p, trace)
    good = cli(*cmd)
    assert good.returncode == 0 and json.loads(good.stdout)["costs"] == HAND["costs"]
    trace.write_bytes(line[1][:-1])
    bad = cli(*cmd)
    assert bad.returncode == 1 and not bad.stdout
    assert json.loads(bad.stderr)["status"] == "malformed"
    assert len(bad.stderr) <= 128 and str(tmp_path).encode() not in bad.stderr


@pytest.fixture(scope="module")
def grid(api):
    return encode(api[0].profile("grid16"))


def test_lattice_edges(grid):
    profile = json.loads(grid)["resources"]
    pairs = set()
    for q in range(256):
        if q % 16 < 15:
            pairs.update(((q, q + 1), (q + 1, q)))
        if q < 240:
            pairs.update(((q, q + 16), (q + 16, q)))
    assert len(pairs) == 960
    assert list(map(tuple, profile["directed_cx"]["value"])) == sorted(pairs)
    for key in ("sites", "ancilla_sites", "data_sites"):
        assert profile[key]["value"] == list(range(256))


@pytest.fixture(scope="module")
def source(api):
    stim = pytest.importorskip("stim")
    if stim.__version__ != "1.16.0":
        pytest.skip("source generation needs Stim 1.16.0")
    pytest.importorskip("numpy")
    return import_module("memory_checks.producer").produce


@pytest.fixture(scope="module")
def steane_program(api, grid, source):
    e4 = source("steane", "x", 3)
    return e4, api[2].produce("steane", "x", 31, grid, e4)


@pytest.mark.parametrize("code", ["steane", "toric2"])
@pytest.mark.parametrize("basis", ["x", "z"])
def test_small_signed_flows(api, grid, source, code, basis):
    import stim

    _, reader, candidate = api
    raw = source(code, basis, 3)
    task = (code, basis, 31, grid)
    assert reader.star(code, basis, grid, raw)["status"] == "unknown"
    trace = candidate.produce(*task, raw)
    plan = json.loads(trace)["body"]["plan"]
    result = reader.inspect(*task, trace, raw)
    assert result["status"] == "checked"
    assert result["costs"]["inter_round_waits"] == [2, 2]
    assert result["final_map"] != plan["initial_map"]
    assert result["evidence_ref"] == sha256(trace).hexdigest()
    # A separate physical Clifford check uses native SWAP and the source rows,
    # without the reader's placement evolution or backwards propagation.
    circuit = stim.Circuit()
    by_cell = {}
    for part in [*plan["rounds"], plan["readout"]]:
        for _, gate, site, *args in part:
            if gate == "M":
                by_cell[args[0]] = circuit.num_measurements
            circuit.append(gate, [site, *args] if gate in ("CX", "SWAP") else [site])
    data = json.loads(raw)["body"]["source"]

    def pauli(s, row):
        p = stim.PauliString(circuit.num_qubits)
        for q in row:
            p[plan["initial_map"][q]] = s.upper()
        return p

    checks = [pauli(s, row) for s in "xz" for row in data["code"]["h" + s]]
    for i, p in enumerate(checks * 3):
        assert circuit.has_flow(stim.Flow(input=p, measurements=[i]))
    for cells in plan["detectors"][len(checks) :]:
        assert circuit.has_flow(stim.Flow(measurements=[by_cell[c] for c in cells]))
    for cells, row in zip(plan["observables"], data["frame"][basis + "_logicals"], strict=True):
        assert circuit.has_flow(
            stim.Flow(input=pauli(basis, row), measurements=[by_cell[c] for c in cells])
        )
    assert result["ideal_parities"] == len(plan["detectors"]) + len(plan["observables"])


@pytest.mark.parametrize(
    "fault,reason",
    [
        ("ancilla", "logical_operation"),
        ("readout", "logical_operation"),
        ("cell", "write_address"),
        ("barrier", "early_start"),
        ("permutation", "final_map"),
        ("detector", "detectors"),
        ("frame", "observables"),
        ("swap", "connectivity"),
        ("swap_site", "occupancy"),
        ("motion", "gate"),
        ("cost", "cost_mismatch"),
        ("overlap", "overlap"),
        ("pin", "request_binding"),
    ],
)
def test_resealed_grid_mutations(api, grid, steane_program, fault, reason):
    c, reader, _ = api
    raw, program = steane_program
    data = json.loads(program)
    plan = data["body"]["plan"]
    part = plan["rounds"][0]
    swap = next(e for e in part if e[1] == "SWAP")
    if fault == "ancilla":
        part[0][2] = (part[0][2] + 1) % 13
    elif fault == "readout":
        plan["readout"][0][2] = (plan["readout"][0][2] + 1) % 13
    elif fault == "cell":
        plan["readout"][1][3] = 24
    elif fault == "barrier":
        plan["rounds"][1][0][0] -= 1
    elif fault == "permutation":
        plan["final_map"] = plan["initial_map"]
    elif fault == "detector":
        plan["detectors"][0] = [0]
    elif fault == "frame":
        plan["observables"].pop()
    elif fault == "swap":
        swap[2:] = [0, 12]
    elif fault == "swap_site":
        swap[2:] = [12, 13]
    elif fault == "motion":
        swap[1] = "MOVE"
    elif fault == "cost":
        plan["costs"]["cx"] -= 3
    elif fault == "overlap":
        plan["readout"][2][0] -= 1
    elif fault == "pin":
        data["body"]["request"]["logical_frame"] = "0" * 64
    with pytest.raises(c.Rejection, match=reason):
        reader.inspect("steane", "x", 31, grid, seal(data), raw)


def test_alternative_import(api, grid, steane_program):
    # Add two cancelling SWAPs after the first reset and choose a different
    # classical memory layout. Accept this costlier, externally edited plan.
    raw, wire = steane_program
    data = json.loads(wire)
    data["body"]["producer"] = {"name": "independent", "version": "1"}
    p = data["body"]["plan"]
    parts = [*p["rounds"], p["readout"]]
    for part in parts:
        for e in part:
            if e[0]:
                e[0] += 12
            if e[1] == "M":
                e[3] = 24 - e[3]
                e[4] += 12
    parts[0][1:1] = [[1, "SWAP", 0, 1], [7, "SWAP", 0, 1]]
    for key in ("detectors", "observables"):
        p[key] = [[24 - x for x in row] for row in p[key]]
    cost = p["costs"]
    cost["swap"] += 2
    cost["cx"] += 6
    cost["cycle_slots"][0] += 12
    cost["extraction_slots_total"] += 12
    cost["output_ready"] += 12
    cost["idle_site_slots"] += 12 * (13 - 2)
    result = api[1].inspect("steane", "x", 31, grid, seal(data), raw)
    assert result["record_to_cell"] == list(range(25))
    assert result["costs"]["extraction_slots_total"] == 1588


def test_pinned_e4_and_isolated_cli(api, grid, steane_program, tmp_path):
    c, reader, _ = api
    raw, program = steane_program
    with pytest.raises(c.Rejection, match="invalid_source"):
        reader.inspect("steane", "z", 31, grid, program, raw)
    with pytest.raises(c.Rejection, match="request_binding"):
        reader.inspect("steane", "x", 37, grid, program, raw)
    doc = json.loads(raw)
    doc["body"]["ir"]["observables"][0][0] -= 1
    with pytest.raises(c.Rejection, match="invalid_source"):
        reader.inspect("steane", "x", 31, grid, program, seal(doc))
    files = [tmp_path / s for s in ("grid", "plan", "input")]
    for f, blob in zip(files, (grid, program, raw), strict=True):
        f.write_bytes(blob)
    result = cli("inspect", "steane", "x", "31", *files[:2], "--e4", files[2])
    assert result.returncode == 0 and not result.stderr
    assert json.loads(result.stdout)["ideal_parities"] == 22
    files[2].write_bytes(seal(doc))
    failure = cli("inspect", "steane", "x", "31", *files[:2], "--e4", files[2])
    assert failure.returncode == 1 and not failure.stdout
    assert json.loads(failure.stderr)["violation"] == "invalid_source"


@pytest.mark.parametrize("code,seed,k", [("a2", 37, 28), ("target", 43, 30)])
def test_gb_star_and_grid(api, grid, source, code, seed, k):
    _, reader, candidate = api
    raw = source(code, "z", 3)
    star = reader.star(code, "z", grid, raw)
    assert star["status"] == "infeasible" and star["costs"] is None
    assert star["degree"] == {s: dict(required=10, available=4) for s in "xz"}
    program = candidate.produce(code, "z", seed, grid, raw)
    r = reader.inspect(code, "z", seed, grid, program, raw)
    cost = r["costs"]
    assert r["status"] == "checked" and r["ideal_parities"] == 441 + k
    assert sorted(r["final_map"]) == list(range(252))
    assert r["record_to_cell"] == list(reversed(range(504)))
    assert cost["peak_sites"] == 252 and cost["readout_slots"] == 378
    assert cost["cx"] == 3780 + 3 * cost["swap"]
    total = 3 * (126 * 5 + 1260 * 2) + 6 * cost["swap"] + 4
    assert cost["extraction_slots_total"] == total
    assert cost["idle_site_slots"] == 252 * total - 3 * 126 * 5 - 4 * cost["cx"]
