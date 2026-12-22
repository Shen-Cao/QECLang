"""Exercise issued predicates, including adversarial records with recomputed edges."""

from contextlib import contextmanager
from copy import deepcopy
from hashlib import sha256
from itertools import product
from pathlib import Path
import subprocess
import sys

import pytest

from qeclang.evidence import canonical_bytes, digest, inspect, make_request, preflight, produce
from qeclang.evidence import protocol, reader

STEANE = dict(n=7, hx=[85, 102, 120], hz=[85, 102, 120])
ASYMMETRIC = dict(n=3, hx=[0, 3, 6, 3], hz=[])


def request(css=STEANE, **options):
    return make_request(deepcopy(css), source="sample-1", node="code", **options)


def facts(result):
    return {p["predicate"]: p["value"] for p in result["predicates"]}


def rehash(record):
    record["edge"][1] = digest(record["artifact"])
    return record


def refused(q, r):
    result = inspect(q, r)
    assert result["status"] == "verification_failed", result
    assert result["predicates"] == [] and not result["verified"]


def test_canonical_steane_and_reader_isolation(monkeypatch):
    q = request()
    assert canonical_bytes({"y": 1, "a": "é"}) == b'{"a":"\\u00e9","y":1}'
    r = produce(canonical_bytes(q))
    assert canonical_bytes(r) == canonical_bytes(produce(q))
    monkeypatch.setattr("qeclang.evidence.producer._span", None)
    monkeypatch.setattr("qeclang.evidence.producer._search", None)
    result = inspect(q, canonical_bytes(r))
    assert result["status"] == "checked"
    values = facts(result)
    assert values["rank"] == dict(x=3, z=3) and values["k"] == 1
    for s in ("x", "z", "full"):
        assert values[s] == dict(upper=3, lower=3, exact=3)
    assert {p["assurance"] for p in result["predicates"]} == {
        "independently_checked",
        "relation_checked",
    }
    result["predicates"][0]["value"] = 99
    refused(q, result)
    assert facts(inspect(q, r))["rank"] == dict(x=3, z=3)


@pytest.mark.parametrize(
    "raw",
    [
        '{"a":1,"a":2}',
        "NaN",
        "Infinity",
        "1e999",
        "[" * 50 + "]" * 50,
        b" " * 65537,
        b"\xff",
        str(1 << 80),
    ],
)
def test_json_rejection(raw):
    with pytest.raises(ValueError):
        produce(raw)
    refused(request(), raw)


@pytest.mark.parametrize(
    "key,value",
    [
        ("schema", "future"),
        ("extra", 0),
        ("sector", "pauli"),
        ("metric", "cost"),
        ("required", ["rank", "rank"]),
        ("source", False),
        ("expected", "wrong"),
        ("node", ""),
        ("policy", "trust"),
        ("permutation", dict(x=[0, 1, 1], z=[0, 1, 2])),
    ],
)
def test_closed_request(key, value):
    q = request()
    q[key] = value
    with pytest.raises(ValueError):
        preflight(q)


@pytest.mark.parametrize(
    "css",
    [
        dict(n=True, hx=[], hz=[]),
        dict(n=1.0, hx=[], hz=[]),
        dict(n=10**12, hx=[], hz=[]),
        dict(n=1, hx=[0] * 65, hz=[]),
        dict(n=1, hx=[2], hz=[]),
        dict(n=1, hx=[False], hz=[]),
        dict(n=2, hx=[], hz=[-1]),
    ],
)
def test_bad_shapes(css):
    with pytest.raises(ValueError):
        request(css)


def test_preflight_before_search(monkeypatch):
    monkeypatch.setattr("qeclang.evidence.producer._span", None)
    q = request()
    q["limits"]["candidates"] = 253
    with pytest.raises(ValueError, match="budget"):
        produce(q)
    q = request()
    q["input"]["hx"].reverse()
    with pytest.raises(ValueError, match="presentation"):
        produce(q)


@pytest.mark.parametrize(
    "key,value",
    [
        ("schema", "v2"),
        ("status", "ok"),
        ("inspection", {}),
        ("assurance", "independently_checked"),
        ("assumptions", []),
        ("request", "wrong"),
    ],
)
def test_closed_record(key, value):
    q = request()
    r = produce(q)
    r[key] = value
    refused(q, r)


def test_substitution_and_generator_direction():
    q = request(ASYMMETRIC, permutation=dict(x=[1, 2, 0, 3], z=[]))
    r = produce(q)
    assert r["artifact"]["target"]["hx"] == [3, 6, 0, 3]
    checked = facts(inspect(q, r))
    assert checked["x"]["exact"] == 1 and checked["z"]["exact"] == 3
    assert checked["row_permutation"] == q["permutation"]
    for changes in (
        dict(source="sample-2"),
        dict(node="other"),
        dict(sector="x"),
        dict(policy="exact"),
        dict(permutation=dict(x=[2, 0, 1, 3], z=[])),
    ):
        other = q | changes
        refused(other, r)
        mixed = produce(other)
        mixed["artifact"] = r["artifact"]
        refused(other, rehash(mixed))
    for rows in ([3, 6, 3], [6, 3, 0, 3], [6, 0, 3, 3], [6, 3, 0, 6]):
        bad = deepcopy(r)
        bad["artifact"]["target"]["hx"] = rows
        refused(q, rehash(bad))
    bad = deepcopy(r)
    bad["artifact"]["permutation"]["x"] = [1, 1, 0, 3]
    refused(q, rehash(bad))
    for css in (dict(n=3, hx=[0, 6, 3, 6], hz=[]), dict(n=3, hx=[], hz=[0, 3, 6, 3])):
        refused(request(css), r)
    r["artifact"]["proofs"]["x"] = r["artifact"]["proofs"]["z"]
    refused(q, rehash(r))


@pytest.mark.parametrize(
    "change",
    [
        dict(word=0),
        dict(dual=0),
        dict(weight=2),
        dict(word=128),
        dict(dual=1),
        dict(word=1, weight=1),
    ],
)
def test_corrupt_logical(change):
    q = request()
    r = produce(q)
    r["artifact"]["proofs"]["x"].update(change)
    refused(q, rehash(r))


def test_fabricated_complete_layer_has_a_logical():
    q = request(dict(n=3, hx=[], hz=[]))
    r = produce(q)
    r["artifact"]["proofs"]["x"].update(word=3, dual=1, weight=2, layers=[3])
    refused(q, rehash(r))
    assert inspect(q, r)["reason"] == "logical in excluded layer"


def test_cache_cannot_certify_scalar_or_replace_missing_layer():
    q = request()
    r = produce(q)
    r["reported"]["x"]["exact"] = 7
    r["producer"]["cache"] = True
    r["artifact"]["proofs"]["x"]["layers"].pop()
    refused(q, r)
    result = inspect(q, rehash(r))
    assert result["status"] == "partial"
    assert facts(result)["full"] == facts(result)["x"] == {"upper": 3}
    assert facts(result)["z"]["exact"] == 3
    r["artifact"]["proofs"].clear()
    assert set(facts(inspect(q, rehash(r)))) == {"rank", "k", "row_permutation"}


def test_intervals_mandatory_checks_and_reader_budget():
    q = request(through=1, sector="z", candidates=7)
    values = facts(inspect(q, produce(q)))
    assert "full" not in values and "x" not in values
    assert values["z"] == dict(lower=2, upper=3)
    strict = q | dict(policy="exact")
    refused(strict, produce(strict))
    q = request(required=["lower"])
    r = produce(q)
    result = inspect(q, r, max_work=128)
    assert result["status"] == "budget_exhausted" and not result["predicates"]
    assert facts(inspect(q, r, max_work=255))["full"]["exact"] == 3
    r["artifact"]["proofs"]["z"]["layers"].pop()
    refused(q, rehash(r))


@pytest.mark.parametrize(
    "status",
    [
        "invalid_input",
        "unsupported",
        "dependency_missing",
        "version_mismatch",
        "backend_error",
        "evidence_unavailable",
        "verification_failed",
    ],
)
def test_terminal_status(status):
    q = request()
    result = inspect(q, produce(q) | dict(status=status))
    assert result["status"] == status and not result["predicates"]


@pytest.mark.parametrize("status", ["timeout", "budget_exhausted"])
def test_interruption(status):
    q = request()
    values = facts(inspect(q, produce(q) | dict(status=status)))
    assert values == {s: dict(upper=3) for s in ("x", "z", "full")}
    q = request(milliseconds=0)
    r = produce(q)
    assert r["status"] == "timeout" and not facts(inspect(q, r))


def test_empty_shapes_and_bad_commutation():
    q = request(dict(n=0, hx=[0], hz=[]))
    r = produce(q)
    assert facts(inspect(q, r))["no_logicals"]
    assert not facts(inspect(q, r | dict(status="timeout")))
    q = request(dict(n=1, hx=[1], hz=[1]))
    r = produce(q)
    assert r["status"] == "invalid_input"
    refused(q, r | dict(status="completed"))


def test_exhaustive_single_row_codes():
    # Identify nontrivial logical classes by exhaustive odd pairing.
    for n in range(4):
        words = range(1 << n)
        for x, z in product(words, repeat=2):
            if (x & z).bit_count() % 2:
                continue
            q = request(dict(n=n, hx=[x], hz=[z]))
            values = facts(inspect(q, produce(q)))
            assert values["k"] == n - bool(x) - bool(z)
            for s, a, b in (("x", x, z), ("z", z, x)):
                weights = [
                    u.bit_count()
                    for u, v in product(words, repeat=2)
                    if (u & b).bit_count() % 2 == 0
                    and (v & a).bit_count() % 2 == 0
                    and (u & v).bit_count() % 2
                ]
                if weights:
                    assert values[s]["exact"] == min(weights)
                else:
                    assert values["no_logicals"] and s not in values


def test_isolated_stdlib_and_v1_steane():
    root = Path(__file__).resolve().parents[1]
    subprocess.run(
        [
            sys.executable,
            "-I",
            "-S",
            "-c",
            """
import sys
sys.path.insert(0,"src")
from qeclang.evidence import make_request,produce,inspect
from qeclang.workflow import Program,execute,inspect_run,replay
q=make_request(dict(n=1,hx=[],hz=[]),source="demo",node="code")
assert inspect(q,produce(q))["status"]=="checked"
program=Program.load("examples/programs/exact_steane.json")
run=execute(program)
assert run["status"]=="completed" and replay(program,run)
report=inspect_run(program,run)
assert report["status"]=="checked"
assert any(c["node"]=="distance" and c["status"]=="exact" and c["value"]==3
           for c in report["claims"])
assert not set(sys.modules).intersection({"numpy","scipy","cvxpy","stim","qldpc"})
""",
        ],
        cwd=root,
        check=True,
    )


def test_witness_scan_reservation_and_layer_free_upper():
    with pytest.raises(ValueError, match="witness budget"):
        request(through=0, candidates=0, witness_candidates=507)
    q = request(through=0, candidates=0, witness_candidates=508)
    result = inspect(q, produce(q))
    assert facts(result)["full"] == dict(lower=1, upper=3)
    assert "x exclusion through 0" in result["verified"]


def test_bad_paired_dual_and_wrong_metadata():
    q = request()
    r = produce(q)
    r["artifact"]["proofs"]["x"]["dual"] = 85
    refused(q, rehash(r))
    for key, value in (("cache", 1), ("cutoff", 2), ("version", None), ("extra", 0)):
        r = produce(q)
        r["producer"][key] = value
        refused(q, r)


def test_pinned_bytes_and_source_sample_binding():
    css = deepcopy(ASYMMETRIC)
    q = make_request(css, source=digest({"model": "ideal", "sample": 1}), node="code")
    encoded = b'{"hx":[0,3,6,3],"hz":[],"n":3}'
    assert canonical_bytes(css) == encoded
    assert q["expected"] == sha256(encoded).hexdigest()
    css["hx"].reverse()
    assert canonical_bytes(q["input"]) == encoded
    r = produce(q)
    for model, sample in (("noisy", 1), ("ideal", 2)):
        other = q | {"source": digest({"model": model, "sample": sample})}
        mixed = produce(other)
        refused(q, mixed)
        mixed["artifact"]["proofs"]["x"] = r["artifact"]["proofs"]["x"]
        refused(other, rehash(mixed))
    # Equal X and Z checks must not conceal a sector swap.
    q = request()
    r = produce(q)
    r["artifact"]["proofs"]["x"] = r["artifact"]["proofs"]["z"]
    refused(q, rehash(r))


def test_both_generator_identities_are_required(monkeypatch):
    maps = dict(
        x_forward=[[1, 2], [2]], x_reverse=[[], [0, 1], [1], [0, 1]], z_forward=[[]], z_reverse=[]
    )
    q = request(ASYMMETRIC, row_maps=maps)
    r = produce(q)
    assert r["artifact"]["target"] == dict(n=3, hx=[5, 6], hz=[0])
    reverse = deepcopy(maps)
    reverse["x_reverse"][1] = [0]
    wrong = request(ASYMMETRIC, row_maps=reverse)
    bad = produce(wrong)
    assert bad["status"] == "invalid_input"
    refused(wrong, bad | {"status": "completed"})
    monkeypatch.setattr("qeclang.evidence.producer._image", None)
    result = inspect(q, r)
    assert facts(result)["row_equivalence"] == maps
    assert facts(result)["z"]["exact"] == 3
    r["artifact"]["target"]["hx"][0] = 3
    refused(q, rehash(r))
    with pytest.raises(ValueError):
        request(ASYMMETRIC, row_maps=maps, permutation={"x": [0, 1, 2, 3], "z": []})
    for forward in ([[1, 1]], [[4]], [[True]], [[]] * 65):
        with pytest.raises(ValueError):
            request(ASYMMETRIC, row_maps=maps | {"x_forward": forward})


def test_false_report_never_changes_predicates():
    q = request(through=1)
    r = produce(q)
    before = facts(inspect(q, r))
    assert r["reported"]["full"] == dict(lower=2, upper=3, exact=None)
    r["producer"]["cache"] = True
    r["reported"].update(k=7, rank=dict(x=0, z=0), full=dict(lower=2, upper=2, exact=2))
    after = facts(inspect(q, r))
    assert after == before and after["full"] == dict(lower=2, upper=3)
    refused(q, r | {"assurance": "relation_checked"})


@pytest.mark.parametrize(
    "options", [{"policy": "exact"}, {"required": ["upper"]}, {"required": ["lower"]}]
)
def test_no_logicals_cannot_satisfy_finite_obligation(options):
    q = request(dict(n=2, hx=[1], hz=[2]), **options)
    refused(q, produce(q))


def test_interrupted_after_one_sector(monkeypatch):
    from qeclang.evidence import producer

    original = producer._search

    def interrupted(css, sector, *args):
        if sector == "z":
            raise TimeoutError
        return original(css, sector, *args)

    monkeypatch.setattr(producer, "_search", interrupted)
    q = request()
    r = produce(q)
    assert r["status"] == "timeout"
    result = inspect(q, r)
    assert result["execution"] == "timeout" and result["status"] == "partial"
    assert facts(result) == {"x": {"upper": 3}, "full": {"upper": 3}}
    q = request(required=["upper"])
    refused(q, produce(q))


def test_wire_rejections_before_any_math(monkeypatch):
    monkeypatch.setattr("qeclang.evidence.producer._presentation", None)
    q = request()
    encoded = canonical_bytes(q)
    duplicate = encoded.replace(b'"n":7', b'"n":7,"n":7')
    with pytest.raises(ValueError, match="duplicate"):
        produce(duplicate)
    for field, value in (
        ("candidates", True),
        ("milliseconds", -1),
        ("extra", 0),
        ("through", 8),
        ("witness_candidates", 1.0),
    ):
        with pytest.raises(ValueError):
            produce(q | {"limits": q["limits"] | {field: value}})
    cycle = []
    cycle.append(cycle)
    with pytest.raises(ValueError, match="cyclic"):
        preflight(q | {"required": cycle})


def test_independent_timeout_and_reader_work_refusal():
    q = request(ASYMMETRIC, through=0)
    r = produce(q)
    assert facts(inspect(q, r))["full"]["exact"] == 1
    assert "exact" not in facts(inspect(q, r))["z"]
    result = inspect(q, r, max_work=0)
    assert result["status"] == "budget_exhausted" and result["execution"] == "completed"
    assert result["predicates"] == result["verified"] == []


def test_only_complete_exclusions_can_issue_a_full_lower_bound():
    q = request(through=2)
    r = produce(q)
    for proof in r["artifact"]["proofs"].values():
        for key in ("word", "dual", "weight"):
            del proof[key]
    result = inspect(q, rehash(r))
    assert result["status"] == "partial"
    assert all(facts(result)[s] == {"lower": 3} for s in ("x", "z", "full"))
    assert not any("pairing" in item for item in result["verified"])
    assert not facts(inspect(q, r | {"status": "budget_exhausted"}))
    r["artifact"]["proofs"]["x"]["layers"].pop()
    left = facts(inspect(q, rehash(r)))
    assert "x" not in left and "full" not in left and left["z"] == {"lower": 3}


def test_complete_coverage_is_recomputed_without_a_witness():
    q = request(through=3)
    r = produce(q)
    proof = r["artifact"]["proofs"]["x"]
    r["artifact"]["proofs"]["x"] = dict(origin=proof["origin"], sector="x", layers=[7, 21, 35])
    refused(q, rehash(r))
    assert inspect(q, r)["reason"] == "logical in excluded layer"


def test_relabelled_word_is_rechecked_against_physical_sites():
    q = request(dict(n=3, hx=[1], hz=[]))
    r = produce(q)
    # Besides exchanging columns, an attacker might also rewrite all digest bindings.
    other = request(dict(n=3, hx=[2], hz=[]))
    wrong = produce(other)["artifact"]["proofs"]["x"]
    assert wrong["word"] == 1
    r["artifact"]["proofs"]["x"] = wrong | {"origin": r["request"]}
    refused(q, rehash(r))
    assert inspect(q, r)["reason"] == "invalid logical pair"


@contextmanager
def observe_calls(callback):
    """Schedule caller edits at deterministic handoffs without replacing library code."""
    previous = sys.getprofile()
    sys.setprofile(callback)
    try:
        yield
    finally:
        sys.setprofile(previous)


def test_record_snapshot_survives_edit_after_envelope():
    q = request(through=2, policy="exact")
    r = produce(q)
    original = digest(r)
    proof = r["artifact"]["proofs"]["x"]

    def edit(frame, event, arg):
        if event == "call" and frame.f_code is reader._verify.__code__:
            proof.update(word=128, dual=128, weight=1, layers=[])

    with observe_calls(edit):
        checked = inspect(q, r)
    assert proof["word"] == 128 and digest(r) != original
    assert checked["status"] == "checked" and checked["record"] == original
    assert facts(checked)["x"]["exact"] == facts(checked)["full"]["exact"] == 3
    refused(q, rehash(r))


def test_request_snapshot_survives_edit_after_budget_read():
    q = request(through=2, candidates=56)
    original = digest(q)

    def edit(frame, event, arg):
        # Change only the caller's dictionary once the producer has read the cap.
        if (
            event == "return"
            and frame.f_code is protocol.integer.__code__
            and frame.f_back.f_code is preflight.__code__
            and arg == 56
        ):
            q["limits"]["candidates"] = 0

    with observe_calls(edit):
        record = produce(q)
    assert q["limits"]["candidates"] == 0 and digest(q) != original
    assert record["status"] == "completed" and record["request"] == original
    with pytest.raises(ValueError, match="candidate budget"):
        produce(q)


@pytest.mark.parametrize("relation", ["permutation", "row_maps"])
@pytest.mark.parametrize("field", ["n", "hx", "hz"])
@pytest.mark.parametrize(
    "status,work", [("completed", 0), ("completed", 1), ("dependency_missing", 1)]
)
def test_target_shape_precedes_verification_and_status(relation, field, status, work):
    options = {}
    if relation == "row_maps":
        # The requested target has different row counts from the input in both sectors.
        options["row_maps"] = dict(
            x_forward=[[0], []], x_reverse=[[0]], z_forward=[[]], z_reverse=[]
        )
    q = request(dict(n=3, hx=[1], hz=[]), **options)
    r = produce(q)
    assert inspect(q, r)["status"] == "checked"
    r["status"] = status
    target = r["artifact"]["target"]
    if field == "n":
        target["n"] += 1
    else:
        target[field].append(0)
    rehash(r)
    calls = []

    def observe(frame, event, arg):
        if event == "call" and frame.f_code in (
            reader._verify.__code__,
            reader._code.__code__,
            reader._relation.__code__,
        ):
            calls.append(frame.f_code.co_name)

    for payload in (r, canonical_bytes(r)):
        with observe_calls(observe):
            out = inspect(q, payload, max_work=work)
        assert calls == []
        assert out["status"] == "verification_failed" and "execution" not in out
        assert out["predicates"] == out["verified"] == []
