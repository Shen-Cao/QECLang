"""Physical, algebraic and wire-level attacks on the two order-63 packets."""

from hashlib import sha256
from importlib import import_module
import json
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / "examples" / "constructions"
TARGET = (EXAMPLES / "cyclic_126_30_10.json").read_bytes()
A2 = (EXAMPLES / "generalized_bicycle_a2.json").read_bytes()


@pytest.fixture(scope="module")
def api():
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        return import_module("rate_optimum.e2_record"), import_module("rate_optimum.e2_reader")
    finally:
        sys.path.pop(0)


@pytest.fixture(scope="module")
def packet(api):
    return api[0].produce(A2)


def _wire(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":")).encode()


def _reseal(record):
    # Exercise the actual predicates even when the sender can update every digest.
    claim = {"schema": record["schema"], "body": record["body"]}
    return _wire({**claim, "sha256": sha256(_wire(claim)).hexdigest()})


@pytest.mark.parametrize(
    "manifest,rank,k,d,halves,weights,incidences",
    [
        (TARGET, 48, 30, 10, 1287002, (48, 46), (1892, 1964)),
        (A2, 49, 28, 8, 31254, (46, 48), (1874, 1904)),
    ],
)
def test_full_replay(api, manifest, rank, k, d, halves, weights, incidences):
    producer, reader = api
    wire = producer.produce(manifest)
    assert wire == _wire(json.loads(wire)) == producer.produce(_wire(json.loads(manifest)))
    with pytest.raises(reader.ReplayLimit, match="half budget"):
        reader.inspect(manifest, wire, max_halves=halves - 1)
    verdict = reader.inspect(manifest, wire, max_halves=halves)
    assert verdict["status"] == "checked" and verdict["gap"] is None
    assert verdict["n"] == 126 and verdict["frame_pairs"] == verdict["k"] == k
    assert verdict["ranks"] == {"x": rank, "z": rank}
    assert verdict["interval"] == [d, d] and verdict["distance"] == d
    assert verdict["halves"] == halves
    for i, s in enumerate(("x", "z")):
        assert verdict["sectors"][s] == [d, d]
        replay = verdict["coverage"][s]
        assert replay["excluded_through"] == d - 1
        assert sum(item["anchored_halves"] for item in replay["layers"]) == halves // 2
        assert replay["layers"][2]["periodic_halves"] == 2
        summary = verdict["profiles"][s]
        assert summary["original"]["row_weights"] == [(10, 63)]
        assert summary["original"]["column_degrees"] == [(5, 126)]
        assert summary["rref"]["rows"] == rank
        assert summary["rref"]["max_weight"] == weights[i]
        assert summary["rref"]["max_degree"] == (31, 33)[i]
        assert summary["rref"]["incidences"] == incidences[i]
    z = verdict["selected"]["z"]
    if manifest == TARGET:
        assert z["sites"] == [0, 5, 11, 32, 33, 34, 88, 93, 101, 108]
        assert sum(1 << i for i in z["dual"]) == 0x18B6518557419
        assert set(z["sites"]) & set(z["dual"]) == {0, 32, 34}
    else:
        assert z["sites"] == [2, 3, 16, 18, 24, 30, 51, 94]
        assert sum(1 << i for i in z["dual"]) == 0x27BF2E964FA63


@pytest.mark.parametrize("manifest,upper", [(TARGET, 10), (A2, 8)])
def test_no_exclusion_is_only_an_upper_bound(api, manifest, upper):
    producer, reader = api
    wire = producer.produce(manifest, witness_only=True)
    result = reader.inspect(manifest, wire, max_halves=0)
    assert result["distance"] is None and result["interval"] == [1, upper]
    assert result["gap"] == "exclusion not requested"
    assert result["coverage"] == {} and result["halves"] == 0


def _swap(rows):
    rows[0], rows[1] = rows[1], rows[0]


def _flip(rows):
    rows[0] = sorted(set(rows[0]) ^ {0})


def _duplicate(rows):
    rows[1] = rows[0]


def _bad_product(rows):
    rows[0] = "0x0"


def _boolean_site(rows):
    rows[0][0] = False


def _columns(checks, mapping):
    for s, rows in checks.items():
        checks[s] = [sorted(mapping(j) for j in row) for row in rows]


def test_small_ordered_check_detects_one_wrong_column_and_swap(api):
    rows = [[0, 1, 3, 5], [1, 2, 3, 4], [0, 2, 4, 5]]
    checks = {"x": rows.copy(), "z": rows.copy()}

    def check():
        return api[1]._ordered(3, (0, 1), (0, 1), checks)

    assert check()[0][0] == 0b101011
    checks["x"][1] = [0, 2, 3, 4]
    with pytest.raises(ValueError, match="ordered x"):
        check()
    checks["x"] = rows.copy()
    _columns(checks, lambda j: {0: 1, 1: 0}.get(j, j))
    with pytest.raises(ValueError, match="ordered x"):
        check()


@pytest.mark.parametrize("mistake", ["invert-a", "invert-b", "blocks", "sectors", "columns"])
def test_a2_literal_direction(api, packet, mistake):
    record = json.loads(packet)
    checks = record["body"]["checks"]
    a, b = (0, 41, 47, 49, 62), (0, 3, 13, 20, 42)

    def rows(first, second):
        return [
            sorted((r + j) % 63 for j in first) + sorted(63 + (r - j) % 63 for j in second)
            for r in range(63)
        ]

    assert checks == {"x": rows(a, b), "z": rows(b, a)}
    if mistake.startswith("invert"):
        if mistake == "invert-a":
            a = tuple(-j for j in a)
        else:
            b = tuple(-j for j in b)
        checks.update(x=rows(a, b), z=rows(b, a))
    elif mistake == "blocks":
        _columns(checks, lambda j: (j + 63) % 126)
    elif mistake == "sectors":
        checks["x"], checks["z"] = checks["z"], checks["x"]
    else:
        _columns(checks, lambda j: {0: 1, 1: 0}.get(j, j))
    with pytest.raises(ValueError, match="ordered x"):
        api[1].inspect(A2, _reseal(record))


@pytest.mark.parametrize(
    "path,damage,reason",
    [
        ("manifest.a.entries", lambda items: items.clear(), "manifest mismatch"),
        ("coordinates.columns", _swap, "physical coordinates"),
        ("coordinates.rows.x", _swap, "physical coordinates"),
        ("checks.z", _swap, "ordered z"),
        ("checks.x", lambda rows: rows.pop(), "ordered x"),
        ("checks.z", _duplicate, "ordered z"),
        ("checks.x", _flip, "ordered x"),
        ("checks.x", _boolean_site, "support"),
        ("checks.z", lambda rows: rows[0].append(126), "support"),
        ("rref.z", _swap, "ordered RREF"),
        ("rref.x", _flip, "generator span"),
        ("rref.x", lambda rows: rows.pop(), "reduced row count"),
        ("rref.z", _duplicate, "generator span"),
        ("profiles.x.rref", lambda obj: obj.update(max_degree=5), "locality"),
        ("ranks", lambda obj: obj.update(x=48), "sector ranks"),
        ("frame.rank_z.u.rows", _bad_product, "rank certificate"),
        ("frame.rank_x.u", lambda obj: obj.update(ncols=127), "max_axis"),
        ("frame", lambda obj: obj.update(source="0" * 64), "frame source"),
        ("frame.x_logicals", _swap, "pairing"),
        ("frame.z_logicals", lambda rows: rows.pop(), "exactly k"),
        ("frame.z_logicals", lambda rows: rows[0].reverse(), "ordered logical supports"),
        ("selected.x", lambda obj: obj.update(dual=[]), "odd overlap"),
        ("selected.z", lambda obj: obj.pop("dual"), "logical pair fields"),
        ("selected.z", lambda obj: obj.update(sites=obj["sites"][:-1], weight=7), "noncommuting"),
        ("selected.x", lambda obj: obj.update(weight=7), "physical weight"),
        ("exclusion.layers", lambda rows: rows.pop(), "exclusion layers"),
        (
            "exclusion.layers",
            lambda rows: rows[-1].update(anchored_halves=15375),
            "exclusion layers",
        ),
        ("exclusion", lambda obj: obj.update(through=9), "exclusion layers"),
        ("exclusion", lambda obj: obj.update(through=7.0), "exclusion layers"),
        ("exclusion", lambda obj: obj.update(cached=True), "exclusion layers"),
    ],
)
def test_resealed_damage(api, packet, path, damage, reason):
    record = json.loads(packet)
    obj = record["body"]
    for key in path.split("."):
        obj = obj[key]
    damage(obj)
    with pytest.raises(ValueError, match=reason):
        api[1].inspect(A2, _reseal(record))


@pytest.mark.parametrize(
    "changes,reason",
    [
        ({"n": 125}, "physical width"),
        ({"k": 30}, "logical dimension"),
        ({"source": "0" * 64}, "manifest digest"),
        ({"distance": 8}, "body fields"),
        ({"cache_hit": True}, "body fields"),
        ({"inspection": {"status": "checked"}}, "body fields"),
    ],
)
def test_forged_claims(api, packet, changes, reason):
    record = json.loads(packet)
    record["body"].update(changes)
    with pytest.raises(ValueError, match=reason):
        api[1].inspect(A2, _reseal(record))


def test_manifest_and_frame_substitution(api, packet):
    producer, reader = api
    changed = json.loads(A2)
    changed["a"]["entries"][0][0] = [[0], [1], [14], [16], [22]]
    with pytest.raises(ValueError, match="unsupported ordered manifest"):
        producer.produce(_wire(changed))
    with pytest.raises(ValueError, match="unsupported ordered manifest"):
        reader.inspect(_wire(changed), packet)
    with pytest.raises(ValueError, match="manifest digest"):
        reader.inspect(TARGET, packet)
    record = json.loads(packet)
    record["body"]["frame"] = json.loads(producer.produce(TARGET))["body"]["frame"]
    with pytest.raises(ValueError, match="frame source"):
        reader.inspect(A2, _reseal(record))


@pytest.mark.parametrize("sector", ["x", "z"])
def test_valid_dual_from_same_coset_cannot_replace_selected_pair(api, packet, sector):
    record = json.loads(packet)
    body = record["body"]
    pair = body["selected"][sector]
    stabilizer = body["checks"]["z" if sector == "x" else "x"][0]
    pair["dual"] = sorted(set(pair["dual"]) ^ set(stabilizer))
    with pytest.raises(ValueError, match=f"different selected {sector.upper()} pair"):
        api[1].inspect(A2, _reseal(record))


def test_wire_rejection(api, packet):
    reader = api[1]
    record = json.loads(packet)
    for wire, reason in [
        (packet + b"\n", "noncanonical"),
        (packet[:-1], "delimiter"),
        (b'{"body":{},' + packet[1:], "duplicate"),
        (b'{"n":NaN}', "nonfinite"),
        (b"[" * 17, "depth"),
        (b" " * 131073, "max_bytes"),
        (b"[" + b"0," * 24001 + b"0]", "max_payload_items"),
        (b"4294967296", "max_integer_bits"),
        (_wire({**record, "schema": "other"}), "schema"),
        (_wire({**record, "sha256": "0" * 64}), "digest"),
        (_wire({**record, "checked": True}), "envelope fields"),
    ]:
        with pytest.raises(ValueError, match=reason):
            reader.inspect(A2, wire)
    for limit in (False, -1, reader.MAX_HALVES + 1):
        with pytest.raises(ValueError, match="invalid half budget"):
            reader.inspect(A2, packet, max_halves=limit)
    with pytest.raises(TypeError, match="record bytes"):
        reader.inspect(A2, bytearray(packet))
    with pytest.raises(ValueError, match="max_bytes"):
        reader.inspect(b" " * 4097, packet)


def test_offline_cli(tmp_path):
    cli = [sys.executable, "-I", "-B", "-S", str(ROOT / "scripts" / "order63_evidence.py")]
    source = EXAMPLES / "generalized_bicycle_a2.json"
    path = tmp_path / "evidence.json"

    def invoke(*args):
        return subprocess.run(cli + list(args), capture_output=True, cwd=tmp_path, timeout=30)

    export = invoke("export", source)
    assert export.returncode == 0, export.stderr
    path.write_bytes(export.stdout)
    refusal = invoke("inspect", source, path, "--max-halves", "31253")
    assert refusal.returncode == 1 and not refusal.stdout
    assert json.loads(refusal.stderr) == {
        "status": "budget_exhausted",
        "reason": "exclusion exceeds half budget",
    }
    accepted = invoke("inspect", source, path)
    assert accepted.returncode == 0, accepted.stderr
    assert json.loads(accepted.stdout)["interval"] == [8, 8]
    path.write_bytes(export.stdout[:-1])
    bad = invoke("inspect", source, path)
    assert bad.returncode == 1 and not bad.stdout
    assert json.loads(bad.stderr)["status"] == "rejected"
