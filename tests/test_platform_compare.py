"""A self-contained comparison archive, checked against physical and hand controls."""

from hashlib import sha256
from importlib import import_module
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]


def encode(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()


def seal(obj):
    obj.pop("sha256")
    return encode({**obj, "sha256": sha256(encode(obj)).hexdigest()})


def digest(root):
    return sha256(
        b"".join(
            f"{sha256(p.read_bytes()).hexdigest()}  {p.name}\n".encode()
            for p in sorted(root.glob("*.log"))
        )
    ).hexdigest()


@pytest.fixture(scope="module")
def api():
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        yield import_module("platform_compare")
    finally:
        sys.path.pop(0)


@pytest.fixture(scope="module")
def source(api):
    if pytest.importorskip("stim").__version__ != "1.16.0":
        pytest.skip("sequential source generation requires Stim 1.16.0")
    pytest.importorskip("numpy")
    return import_module("memory_checks.producer").produce


@pytest.fixture(scope="module")
def small(api, source, tmp_path_factory):
    root = tmp_path_factory.mktemp("small")
    grid = import_module("static_checks.candidate")
    zoned = import_module("mobile_checks.candidate")
    for p in ("grid16", "aod1", "aod10"):
        module = "static_checks" if p == "grid16" else "mobile_checks"
        (root / f"{p}.log").write_bytes(encode(import_module(module + ".contract").profile(p)))
    for b in "xz":
        for t in (1, 3):
            src = source("steane", b, t)
            (root / f"steane-{b}-{t}.log").write_bytes(src)
            for p in ("grid16", "aod1", "aod10"):
                profile = (root / f"{p}.log").read_bytes()
                key = f"{p}-steane-{b}-{t}-31"
                if p == "grid16" and t == 3:
                    task = ("steane", b, 31, profile)
                    raw = grid.produce(*task, src)
                    checked = api.grid.inspect(*task, raw, src)
                else:
                    task = (p, "steane", b, t, 31, profile, src)
                    raw = zoned.produce(*task)
                    checked = api.zoned.inspect(*task, raw)
                (root / f"{key}.log").write_bytes(raw)
                (root / f"{key}-check.log").write_bytes(encode(checked))
    return root


@pytest.fixture(scope="module")
def packet(api, small):
    return api.build(small, digest(small), True)


def test_exact_words_and_endpoints(api, small, packet):
    data = json.loads(packet)["body"]
    assert len(data["files"]) == 31
    assert data["status"] == "small_only" and data["selected"] is None
    assert (
        json.loads(api.inspect(small, digest(small), packet, True))["record"]
        == sha256(packet).hexdigest()
    )
    assert len(data["gate"]) == 4
    for cell in data["gate"]:
        t = cell["rounds"]
        grid, slow, slower = cell["rows"]
        assert len({r["logical_frame"] for r in cell["rows"]}) == 1
        assert slow["route"] == slower["route"]
        assert grid["costs"]["cycle_slots"] == [534, 528, 510][:t]
        for r in cell["rows"]:
            assert r["ideal"] == dict(
                ancilla_results=6 * t,
                detectors=6 * t + 3,
                observables=1,
                terminal_words=[0, 30, 45, 51, 75, 85, 102, 120],
                uniform_denominator=8,
                flips=0,
            )
            c = r["costs"]
            assert c["peak_sites"] == 13 and c["terminal_gate_slots"] == (
                28 if cell["basis"] == "x" else 21
            )
            assert c["output_ready"] == c["last_m_end"] + 2
            if r is grid:
                assert c["service_slots"] == c["program_slots"] + 2
                assert c["cx"] == 24 * t + 3 * c["swap"]
            else:
                assert c["program_slots"] == c["service_slots"] > c["output_ready"]
                assert c["move"] == 4 * 24 * t + 2 * (6 * t + 7)
                assert c["cx"] == 24 * t and c["swap"] == 0
        a, b = slow["costs"], slower["costs"]
        assert b["transport_slots"] == 10 * (a["transport_slots"] - a["transfers"]) + b["transfers"]


@pytest.mark.parametrize(
    "attack",
    ["d2", "winner", "timing", "drop", "slots", "word", "field", "bool", "permutation", "choice"],
)
def test_resealed_comparison(api, small, packet, attack):
    obj = json.loads(packet)
    b = obj["body"]
    row = b["gate"][1]["rows"][0]
    if attack == "d2":
        b["d2"] = "calibrated"
    elif attack == "winner":
        b["ranking"] = "grid16"
    elif attack == "timing":
        row["compiler_seconds"] = 0
    elif attack == "drop":
        b["gate"].pop()
    elif attack == "word":
        row["ideal"]["terminal_words"].pop()
    elif attack == "slots":
        row["costs"]["service_slots"] -= 2
    elif attack == "field":
        del row["profile"]
    elif attack == "bool":
        row["costs"]["swap"] = True
    elif attack == "permutation":
        row["final_map"].reverse()
    else:
        b["selected"] = {"winner": row["id"]}
    with pytest.raises(api.Rejection, match="comparison_mismatch"):
        api.inspect(small, digest(small), seal(obj), True)


@pytest.mark.parametrize(
    "attack,reason",
    [
        ("frame", "binding"),
        ("program", "cost"),
        ("profile", "profile"),
        ("basis", "source"),
        ("check", "inspection_mismatch"),
        ("cap", "comparison_budget"),
        ("missing", "input_file"),
        ("short", "invalid_json"),
        ("large", "byte_limit"),
        ("family", "family"),
        ("truth", "small_gate"),
        ("extra", "body"),
        ("seed", "binding"),
    ],
)
def test_recommitted_inputs(api, small, tmp_path, attack, reason):
    root = shutil.copytree(small, tmp_path / "new")
    key = "grid16-steane-x-1-31"
    file = root / f"{key}.log"
    obj = json.loads(file.read_bytes())
    body = obj["body"]
    if attack == "profile":
        (root / "grid16.log").write_bytes((root / "aod1.log").read_bytes())
    elif attack == "basis":
        (root / "steane-x-1.log").write_bytes((root / "steane-z-1.log").read_bytes())
    elif attack == "check":
        (root / f"{key}-check.log").write_bytes(b"{}")
    elif attack == "missing":
        file.unlink()
    elif attack == "short":
        file.write_bytes(b"{")
    elif attack == "large":
        (root / "aod1.log").write_bytes(b" " * 100001)
    else:
        if attack == "program":
            body["plan"]["costs"]["extraction_slots_total"] += 1
        elif attack == "frame":
            body["request"]["logical_frame"] = "0" * 64
        elif attack == "cap":
            body["seconds"] = 59
        elif attack == "family":
            body["producer"]["version"] = "2"
        elif attack == "extra":
            body["verified"] = True
        elif attack == "seed":
            body["request"]["seed"] = 37
        else:
            body.update(plan=None, compiler_seconds=60, status="timeout")
        file.write_bytes(seal(obj))
        if attack in ("cap", "family", "truth"):
            v = api.zoned.inspect(
                "grid16",
                "steane",
                "x",
                1,
                31,
                (root / "grid16.log").read_bytes(),
                (root / "steane-x-1.log").read_bytes(),
                file.read_bytes(),
            )
            (root / f"{key}-check.log").write_bytes(encode(v))
    with pytest.raises(api.Rejection, match=reason):
        api.build(root, digest(root), True)


def test_order_and_limits(api):
    rows = [
        dict(
            id=f"{p}-{seed}",
            profile=p,
            status="checked",
            seed=seed,
            costs=dict(extraction_slots_total=t, cx=c),
        )
        for p in api.PROFILES
        for seed, t, c in [(43, 2, 4), (41, 2, 4), (31, 3, 1), (37, 2, 6)]
    ]
    panels = [dict(code="a2", basis="z", rows=rows)]
    assert api._comparison(panels) == {"a2-z": {p: p + "-41" for p in api.PROFILES}}
    for failure in ("timeout", "budget_exhausted"):
        rows[-1].update(status=failure, costs=None)
        assert api._comparison(panels) is None


def test_independent_ledger(api, small):
    key = "aod1-steane-x-1-31"
    src = json.loads((small / "steane-x-1.log").read_bytes())["body"]
    body = json.loads((small / f"{key}.log").read_bytes())["body"]
    verdict = json.loads((small / f"{key}-check.log").read_bytes())
    for obj in (verdict, body["plan"]):
        obj["costs"]["distance_um"] += 1
    with pytest.raises(api.Rejection, match="cost_claim"):
        api.recount(body, src, verdict)


def test_ideal_detects_skipped_terminal_h(api, small):
    key = "grid16-steane-x-1-31"
    src = json.loads((small / "steane-x-1.log").read_bytes())["body"]
    body = json.loads((small / f"{key}.log").read_bytes())["body"]
    plan = body["plan"]
    cells = json.loads((small / f"{key}-check.log").read_bytes())["record_to_cell"]
    events = []
    for _, g, *a in plan["rounds"][0] + plan["readout"][1:]:
        events.append((g, a[:1], a[1:]) if g == "M" else (g, a, []))
    with pytest.raises(api.Rejection, match="ideal_parity|terminal_distribution"):
        import_module("platform_checks.ideal").replay(src, plan, events, cells, False)


def test_full_size_candidate(api, source):
    profile = encode(import_module("mobile_checks.contract").profile("aod10"))
    src = source("a2", "z", 3)
    args = ("aod10", "a2", "z", 3, 43, profile, src)
    raw = import_module("mobile_checks.candidate").produce(*args)
    verdict = api.zoned.inspect(*args, raw)
    key = "aod10-a2-z-3-43"
    files = {key: raw, key + "-check": encode(verdict)}
    row = api._candidate(files, "aod10", profile, ("a2", "z", 3), 43, src)
    c = row["costs"]
    assert c["extraction_slots_total"] == 3 * 691552 + 2 * 102
    assert c["readout_slots"] == 102 + 378 + 31864
    assert c["program_slots"] == 2107204 and c["last_m_end"] == 2107062
    assert c["distance_um"] == 784504 and row["events"] == 21168


def cli(*args):
    return subprocess.run(
        [sys.executable, "-I", "-B", "-S", ROOT / "scripts/platform_compare.py", *args],
        capture_output=True,
        check=False,
    )


def test_isolated_archive(small, packet, tmp_path):
    args = [small, "--small", "--digest", digest(small)]
    built = cli("build", *args)
    assert built.returncode == 0 and built.stdout == packet
    path = tmp_path / "private-label"
    path.write_bytes(packet)
    checked = cli("inspect", *args, path)
    assert checked.returncode == 0 and json.loads(checked.stdout)["status"] == "small_only"
    for raw in (packet[:-1], packet + b" ", b'{"x":0,"x":0}', b'{"x":NaN}', b" " * 1000001):
        path.write_bytes(raw)
        rejected = cli("inspect", *args, path)
        assert rejected.returncode == 1 and not rejected.stdout
        assert json.loads(rejected.stderr)["status"] in ("malformed", "budget_exhausted")
        assert len(rejected.stderr) < 160 and b"private-label" not in rejected.stderr
    stale = cli("build", *args[:-1], "0" * 64)
    assert stale.returncode == 1 and not stale.stdout
    assert json.loads(stale.stderr)["violation"] == "archive_digest"


@pytest.mark.parametrize("status", ["budget_exhausted", "timeout"])
def test_reported_stop_keeps_time_without_costs(api, small, status):
    key = "aod1-steane-x-1-31"
    profile = (small / "aod1.log").read_bytes()
    src = (small / "steane-x-1.log").read_bytes()
    obj = json.loads((small / f"{key}.log").read_bytes())
    elapsed = 60 if status == "timeout" else 1
    obj["body"].update(plan=None, status=status, compiler_seconds=elapsed)
    raw = seal(obj)
    verdict = api.zoned.inspect("aod1", "steane", "x", 1, 31, profile, src, raw)
    files = {key: raw, key + "-check": encode(verdict)}
    result = api._candidate(files, "aod1", profile, ("steane", "x", 1), 31, src)
    assert result["compiler_seconds"] == elapsed
    assert result["status"] == status and result["failure_class"] == "reported_limit"
    assert result["costs"] is result["final_map"] is None


def test_families_are_narrower_than_legal_routes(api):
    replay = import_module("platform_checks.replay")
    # Both routes reach the same two grid neighbours, only one walks x first.
    replay._grid_family([("SWAP", [0, 1], []), ("CX", [1, 17], [])])
    with pytest.raises(api.Rejection, match="control_walk"):
        replay._grid_family([("SWAP", [0, 16], []), ("CX", [16, 17], [])])
    with pytest.raises(api.Rejection, match="dock_policy"):
        replay._zoned_family([("MOVE", [0, 258], [1]), ("MOVE", [1, 259], [4])])
    with pytest.raises(api.Rejection, match="return_policy"):
        replay._zoned_family([("MOVE", [0, 260], [1]), ("M", [260], [0, 1])])
    with pytest.raises(api.Rejection, match="track_policy"):
        replay._flight([0, 260], 2, 1)


def test_digest_change_during_replay(api, small, tmp_path):
    root = shutil.copytree(small, tmp_path / "snapshot")
    archive = api.Archive(root, True, digest(root))
    (root / "aod1.log").write_bytes(b"{}")
    with pytest.raises(api.Rejection, match="changed_input"):
        archive["aod1"]
