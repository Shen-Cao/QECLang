"""Offline, synthetic three-site example for docs/workflows/paired-candidates.md."""

from contextlib import ExitStack, contextmanager
from functools import partial
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch


def _json(value):
    # Python equality alone would accept True for 1 (or 1.0 for 1).
    text = json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
    )
    return text.encode("ascii")


def _digest(value):
    return sha256(_json(value)).hexdigest()


def _pin():
    return dict(
        schema="qeclang.ordered-css.v1",
        source="synthetic-repetition-3",
        css=dict(n=3, hx=[], hz=[3, 6]),
    )


HOST = _json(_pin())
SCOPES = {
    "S0": {"x": "x"},
    "S1": {"x": "x", "pair": "x"},
    "S2": {"x": "x", "z": "z", "pair": "both", "local": "both"},
}


def _exact(value):
    return dict(lower=value, upper=value, exact=value)


# Both Z equations force the three X bits equal. A unit Z pairs oddly with X=111.
INTERVAL = dict(x=dict(lower=1, upper=3))
PAIR = INTERVAL | dict(z=_exact(1), full=_exact(1))
EXACT = dict(x=_exact(3), z=_exact(1), full=_exact(1))
INCOMPLETE = dict(x=dict(upper=3), z=_exact(1), full=dict(upper=1))


def _node(name, sector):
    # Literal reservations and call data from the candidate profile, without its constructors.
    scalar, local = name in ("x", "z"), name == "local"
    css = _pin()["css"]
    request = dict(
        schema="qeclang.backend.request.v1",
        source=sha256(HOST).hexdigest(),
        node="scalar_" + name if scalar else name,
        input=css,
        expected=_digest(css),
        metric="hamming",
        sector=sector,
        required=["rank", "relation", "upper"] if name == "pair" else ["rank", "relation"],
        policy="bounds",
        permutation=dict(x=[], z=[0, 1]),
        limits=dict(
            through=2 if local else 0,
            candidates=100_000 if local else 0,
            witness_candidates=100_000,
            milliseconds=60_000,
        ),
    )
    origin = _digest(request)
    proofs, reported = {}, {}
    node = dict(request=request)
    if scalar:
        value, count = (3, 1) if name == "x" else (1, 4)
        method = "brute_force"
        reported[name] = _exact(value)
        node["call"] = dict(
            entry="get_distance_exact",
            before=None,
            after=value,
            return_type="int",
            candidates=count,
        )
    else:
        proofs["x"] = dict(
            origin=origin, sector="x", word=7, dual=1, weight=3, layers=[3, 3] if local else []
        )
        if sector == "both":
            proofs["z"] = dict(origin=origin, sector="z", word=1, dual=7, weight=1, layers=[])
        if local:
            method = "span/support"
            reported = dict(rank=dict(x=0, z=2), k=1, x=_exact(3), z=_exact(1), full=_exact(1))
        else:
            method = "get_logical_ops"
            node["call"] = dict(
                recompute=True,
                field="GF(2)",
                shape=[2, 6],
                rows=dict(x=[7], z=[1]),
                selected=dict.fromkeys(proofs, 0),
            )
    artifact = dict(
        origin=origin, target=_pin()["css"], permutation=dict(x=[], z=[0, 1]), proofs=proofs
    )
    node["record"] = dict(
        schema="qeclang.backend.record.v1",
        request=origin,
        status="completed",
        assumptions=["positive_binary_css", "column_i_is_bit_i"],
        producer=dict(
            name="qeclang.reference" if local else "qldpc",
            version="1" if local else "0.5.0",
            method=method,
            environment="synthetic",
            cutoff=2 if local else 0,
            cache=False,
        ),
        artifact=artifact,
        edge=[request["expected"], _digest(artifact)],
        reported=reported,
        assurance="observed" if name == "pair" else "producer_computed",
    )
    return node


def _package(stage):
    package = dict(
        schema="qeclang.qldpc.candidates.v1",
        stage=stage,
        source=_pin(),
        expansion=None,
        status="completed",
        timeout_ms=60_000,
        environment=dict(
            qldpc="0.5.0",
            python="synthetic",
            numpy="synthetic",
            galois="synthetic",
            numba="synthetic",
        ),
        nodes={name: _node(name, sector) for name, sector in SCOPES[stage].items()},
    )
    _check_edges(package)
    return package


def _check_edges(package):
    assert _json(package["source"]) == HOST
    expected = _digest(json.loads(HOST)["css"])
    for node in package["nodes"].values():
        q, r = node["request"], node["record"]
        artifact = r["artifact"]
        assert q["source"] == sha256(HOST).hexdigest()
        assert q["expected"] == _digest(q["input"]) == expected
        assert r["request"] == artifact["origin"] == _digest(q)
        for proof in artifact["proofs"].values():
            assert proof["origin"] == _digest(q)
        assert r["edge"] == [expected, _digest(artifact)]


def _reseal(record):
    changed = _digest(record["artifact"])
    assert changed != record["edge"][1]
    record["edge"][1] = changed


class _Blocked(AssertionError):
    pass


@contextmanager
def _guard_readers(control=None):
    attempts, triggered = [], []

    def block(label, *args, **kwargs):
        attempts.append(label)
        raise _Blocked(label)

    class NoOptionalImports:
        def find_spec(self, fullname, *args):
            if fullname.partition(".")[0] in OPTIONAL:
                block(fullname)

    def trigger(label, action, *args):
        try:
            action(*args)
        except _Blocked as error:
            assert error.args == (label,)
            triggered.append(label)
        else:
            raise AssertionError(f"unguarded {label}")

    with ExitStack() as stack:
        finder = NoOptionalImports()
        sys.meta_path.insert(0, finder)
        stack.callback(sys.meta_path.remove, finder)
        if control == "imports":
            for name in sorted(OPTIONAL):
                trigger(name, __import__, name)

        from qeclang import evidence
        from qeclang.evidence import producer, scalar_gb
        from qeclang.interop import qldpc_candidates as profile

        # Patch the names used at the call sites as well as their defining modules.
        for module, names in (
            (profile, "export_candidates _foreign produce expand_gb"),
            (profile.bridge, "dependencies plan to_qldpc from_qldpc observe"),
            (evidence, "produce"),
            (producer, "produce _span _search"),
            (scalar_gb, "expand_gb"),
        ):
            for name in names.split():
                label = f"{module.__name__}.{name}"
                stack.enter_context(patch.object(module, name, partial(block, label)))
                if control == "aliases":
                    trigger(label, getattr(module, name))
        yield profile, triggered
        # Include attempts even if a reader caught the exception.
        assert attempts == triggered


OPTIONAL = {"qldpc", "stim", "numpy", "scipy", "galois", "numba", "cvxpy", "scs"}
SRC = Path(__file__).resolve().parents[1] / "src"


if __name__ == "__main__":
    # -I -B -S omits the script directory, site packages and inherited Python paths.
    sys.path.insert(0, str(SRC))
    mode = sys.argv[1]
    assert not OPTIONAL.intersection(sys.modules)
    with _guard_readers(mode) as (profile, triggered):
        assert Path(profile.__file__).resolve().is_relative_to(SRC)
        if mode == "read":
            options = json.loads(sys.argv[2])
            output = profile.read_candidates(sys.stdin.buffer.read(), **options)
        else:
            assert mode in ("imports", "aliases")
            output = triggered
    assert not OPTIONAL.intersection(sys.modules)
    sys.stdout.buffer.write(_json(output))
    sys.exit()
else:
    import pytest
    from qeclang.evidence import inspect
    from qeclang.interop.qldpc_candidates import read_candidates


def _child(mode, *args, data=b""):
    return subprocess.check_output(
        [sys.executable, "-I", "-B", "-S", str(Path(__file__).resolve()), mode, *args],
        input=data,
        timeout=30,
    )


@pytest.fixture(scope="module", autouse=True)
def _offline():
    assert json.loads(_child("imports")) == sorted(OPTIONAL)
    aliases = json.loads(_child("aliases"))
    assert {
        "qeclang.interop.qldpc_candidates.export_candidates",
        "qeclang.interop.qldpc_candidates.produce",
        "qeclang.evidence.produce",
        "qeclang.evidence.producer.produce",
    } <= set(aliases)
    with _guard_readers():
        yield


def _read(package, stage, *, source=HOST, **limits):
    _check_edges(package)
    options = dict(source=source.decode("ascii"), stage=stage, **limits)
    data = _json(package)
    isolated = _child("read", _json(options).decode("ascii"), data=data)
    result = read_candidates(data, **options)
    assert isolated == _json(result)
    if result["checks"]:
        assert result["bundle"] == _digest(package)
        assert result["checks"].keys() == package["nodes"].keys()
        for name, check in result["checks"].items():
            node = package["nodes"][name]
            assert check["request"] == _digest(node["request"])
            assert check["record"] == _digest(node["record"])
    return result


def _check_node(check, status, distances):
    assert check["status"] == status, check
    expected = dict(rank=dict(x=0, z=2), k=1, row_permutation=dict(x=[], z=[0, 1])) | distances
    facts = {p["predicate"]: p["value"] for p in check["predicates"]}
    assert len(facts) == len(check["predicates"])
    assert _json(facts) == _json(expected)
    for p in check["predicates"]:
        relation = p["predicate"] == "row_permutation"
        assert p["assurance"] == ("relation_checked" if relation else "independently_checked")


def _check_nodes(result, stage, *, incomplete=False):
    checks = result["checks"]
    assert checks.keys() == SCOPES[stage].keys()
    _check_node(checks["x"], "partial", {})
    if stage == "S1":
        _check_node(checks["pair"], "checked", INTERVAL)
    if stage == "S2":
        _check_node(checks["z"], "partial", {})
        _check_node(checks["pair"], "checked", PAIR)
        if incomplete:
            _check_node(checks["local"], "partial", INCOMPLETE)
        else:
            _check_node(checks["local"], "checked", EXACT)


def _summary(result, status, reported, predicates, conflicts=()):
    assert result["status"] == status, result
    assert _json(result["reported"]) == _json(reported)
    assert _json(result["predicates"]) == _json(predicates)
    assert result["conflicts"] == list(conflicts)


@pytest.mark.parametrize("stage", ["S0", "S1", "S2"])
def test_stages(stage):
    result = _read(_package(stage), stage)
    if stage == "S0":
        _summary(result, "observed", {"x": 3}, {})
    elif stage == "S1":
        _summary(result, "checked", {"x": 3}, INTERVAL)
    else:
        _summary(result, "checked", {"x": 3, "z": 1}, EXACT)
    _check_nodes(result, stage)


@pytest.mark.parametrize("work", [11, 10])
def test_work(work):
    package = _package("S2")
    result = _read(package, "S2", max_work=work)
    if work == 10:
        assert result["status"] == "budget_exhausted"
        assert result["predicates"] == result["reported"] == result["checks"] == {}
        return

    _summary(result, "checked", {"x": 3, "z": 1}, EXACT)
    _check_nodes(result, "S2")
    # Four fixed checks. Only local X needs the seven-mask scan, since Z has weight one.
    for name, node in package["nodes"].items():
        cost = 1 + (2**3 - 1 if name == "local" else 0)
        check = inspect(node["request"], node["record"], max_work=cost)
        assert _json(check) == _json(result["checks"][name])
        short = inspect(node["request"], node["record"], max_work=cost - 1)
        assert short["status"] == "budget_exhausted"
        assert short["predicates"] == short["verified"] == []


@pytest.mark.parametrize(
    "case", ["layer", "host", "stage", "release", "package", "rows", "shape", "parity"]
)
def test_binding(case):
    stage = "S1" if case == "parity" else "S2"
    package = _package(stage)
    if case == "layer":
        local = package["nodes"]["local"]["record"]
        layers = local["artifact"]["proofs"]["x"]["layers"]
        layers.pop()
        assert layers == [3]
        _reseal(local)
        result = _read(package, stage)
        _summary(result, "partial", {"x": 3, "z": 1}, INCOMPLETE)
        _check_nodes(result, stage, incomplete=True)
        return

    pair = package["nodes"]["pair"]
    record = pair["record"]
    proof = record["artifact"]["proofs"]["x"]
    source = HOST
    if case == "host":
        source = _json(_pin() | {"source": "other"})
    elif case == "stage":
        stage = "S1"
    elif case == "release":
        record["producer"]["version"] = "0.5.1"
    elif case == "package":
        package["environment"]["qldpc"] = "0.5.1"
    elif case == "rows":
        record["artifact"]["target"]["hz"].reverse()
        _reseal(record)
    elif case == "shape":
        del proof["dual"]
        _reseal(record)
    elif case == "parity":
        # S1 selects only X. Its dual still matches the call but overlaps 111 twice.
        proof["dual"] = pair["call"]["rows"]["z"][0] = 3
        _reseal(record)

    generic = inspect(pair["request"], record)
    if case == "shape":
        assert "request" not in generic and "record" not in generic
        assert generic["reason"].startswith("expected fields") and "dual" in generic["reason"]
    else:
        assert generic["request"] == _digest(pair["request"])
        assert generic["record"] == _digest(record)
    if case in ("rows", "shape", "parity"):
        assert generic["status"] == "verification_failed"
        assert generic["predicates"] == generic["verified"] == []
        reason = generic["reason"]
        if case == "rows":
            assert reason == "wrong generator image"
        if case == "parity":
            assert reason == "invalid logical pair"
    else:
        _check_node(generic, "checked", PAIR)
        reason = {
            "host": "wrong profile or source",
            "stage": "wrong profile or source",
            "release": "wrong release",
            "package": "wrong package version",
        }[case]
    result = _read(package, stage, source=source)
    assert result["status"] == "verification_failed" and result["reason"] == reason
    assert result["predicates"] == result["reported"] == result["checks"] == {}


@pytest.mark.parametrize("case", ["S0", "S1", "S2", "local"])
def test_conflict(case):
    stage = "S2" if case == "local" else case
    package = _package(stage)
    name = "local" if case == "local" else "x"
    node = package["nodes"][name]
    record = node["record"]
    original_bundle, original_record = _digest(package), _digest(record)
    original_edge = record["edge"].copy()
    record["reported"]["x"] = _exact(2)
    if name == "x":
        node["call"]["after"] = 2
    result = _read(package, stage)
    assert record["edge"] == original_edge
    assert result["bundle"] != original_bundle
    assert result["checks"][name]["record"] != original_record
    _check_nodes(result, stage)
    if case == "S0":
        _summary(result, "observed", {"x": 2}, {})
    elif case == "S1":
        _summary(result, "checked", {"x": 2}, INTERVAL)
    elif case == "S2":
        _summary(result, "quarantined", {"x": 2, "z": 1}, {}, conflicts=["x"])
        assert _json(result["independent_bounds"]) == _json(EXACT)
    else:
        _summary(result, "checked", {"x": 3, "z": 1}, EXACT)
