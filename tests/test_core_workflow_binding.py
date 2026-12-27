"""A stored CSS witness can serve two nodes only if it meets both declarations."""

from copy import deepcopy
from hashlib import sha256
from importlib import import_module
import json
from typing import NamedTuple
from unittest.mock import Mock

import pytest

from qeclang import analysis, workflow
from qeclang.algebra import BinaryMatrix
from qeclang.analysis import certificates, distance
from qeclang.archive import ArchiveLimits, ArchiveRefused, publish, retrieve
from qeclang.archive.protocol import EvidenceStoreError
from qeclang.io import from_dict
from qeclang.workflow import InspectionLimits, Program, executor, node_checks, operations, reuse_ops
from qeclang.workflow.import_artifact import ImportLimits


def _encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def _digest(value):
    return sha256(_encode(value)).hexdigest()


def _artifact(kind, payload):
    body = {"schema": "qeclang.workflow.artifact.v1", "kind": kind, "payload": payload}
    return {"kind": kind, "digest": _digest(body), "payload": payload}


def _bundle(program, run):
    document = {"schema": "qeclang.evidence_bundle.v1", "program": program.to_dict(), "run": run}
    return _encode(document)


def _key(payload):
    return sha256(b"qeclang.evidence_bundle.v1\0" + payload).hexdigest()


CODE = {"schema": "qeclang.code.v1", "kind": "css", "n": 3, "hx": [[0, 1, 2]], "hz": [[0, 2]]}
LITERAL = {"id": "code", "op": "css.literal", "inputs": [], "params": {"code": CODE}}
SOURCE = _digest(CODE)


def _certificate(sector, operator, dual, weight):
    return {
        "schema": "qeclang.certificate.v1", "kind": "css_logical", "source": SOURCE,
        "claim": {"sector": sector, "distance_upper_bound": weight},
        "certificate": {"sector": sector, "operator": hex(operator), "dual": hex(dual),
                        "weight": weight},
    }


# Both duals pair oddly with X on site 1. The even words outside span(5)
# are exactly 3 and 6, so a Z upper bound of one would be false.
X3 = _certificate("x", 2, 3, 1)
X6 = _certificate("x", 2, 6, 1)
Z2 = _certificate("z", 3, 2, 2)


def _claim(node, certificate):
    return {
        "node": node, "scope": "instance", "predicate": "distance_upper_bound", "source": SOURCE,
        "sector": certificate["claim"]["sector"],
        "bound": certificate["claim"]["distance_upper_bound"],
        "evidence": _artifact("witness", certificate)["digest"],
    }


def _declaration(second):
    def witness(name, record):
        return {"id": name, "op": "css.import_witness", "inputs": ["code"],
                "params": {"certificate": record}}

    return {"schema": "qeclang.program.v1", "outputs": ["first", "second"],
            "nodes": [LITERAL, witness("first", X3), witness("second", second)]}


class Pair(NamedTuple):
    program: Program
    pin: str
    run: dict
    second: dict
    size: int


def _execute_pair(second):
    declaration = _declaration(second)
    pin = _digest(declaration)
    program = Program.from_dict(declaration)
    run = workflow.execute(program)
    assert run["status"] == "completed", run["trace"][-1]
    assert program.fingerprint() == run["program"] == pin

    # Hash the typed preimage, but charge the complete stored object once per digest.
    records = [_artifact("css", CODE), _artifact("witness", X3), _artifact("witness", second)]
    assert [len(_encode(r)) for r in records] == [176, 355, 355]
    unique = {r["digest"]: r for r in records}
    size = sum(len(_encode(r)) for r in unique.values())
    assert (len(unique), size) == ((2, 531) if second == X3 else (3, 886))
    assert run["artifacts"] == unique
    assert run["outputs"] == {"first": records[1]["digest"], "second": records[2]["digest"]}
    used = run["ledger"]["used"]
    assert (used["artifact_bytes"], used["witness_imports"], used["candidates"]) == (size, 2, 0)
    charges = [(s["node"], s["spent"]["artifact_bytes"], s["spent"]["witness_imports"])
               for s in run["trace"]]
    assert charges == [("code", 176, 0), ("first", 355, 1), ("second", size - 531, 1)]
    return Pair(program, pin, run, second, size)


def _guard_reads(monkeypatch, program):
    """Block producer entry points and their imported aliases after making the controls."""
    def forbidden(*args, **kwargs):
        raise AssertionError("producer called during inspection")

    code = from_dict(CODE)
    for owner, names in (
        (workflow, ("execute", "replay")),
        (executor, ("execute", "replay", "evaluate")),
        (operations, ("evaluate", "apply_reuse", "css_distance", "certify_css_logical")),
        (reuse_ops, ("apply_reuse",)),
        (analysis, ("css_distance",)),
        (distance, ("css_distance",)),
        (certificates, ("certify_css_logical",)),
        (BinaryMatrix, ("solve", "rank", "rref", "row_basis", "nullspace")),
    ):
        for name in names:
            monkeypatch.setattr(owner, name, forbidden)
    with pytest.raises(AssertionError, match="producer called"):
        workflow.execute(program)
    with pytest.raises(AssertionError, match="producer called"):
        operations.css_distance(code, "x")
    with pytest.raises(AssertionError, match="producer called"):
        code.hx.solve(0)

    # Observe each node and its actual admission separately, including on cache hits.
    inspector = import_module("qeclang.workflow.inspect_run")
    inspect_node = inspector.inspect_node
    admit_witness = node_checks.admit_witness
    events = []

    def visit(node, *args, **kwargs):
        events.append(node.id)
        return inspect_node(node, *args, **kwargs)

    def admit(code, record):
        events.append(record)
        return admit_witness(code, record)

    monkeypatch.setattr(inspector, "inspect_node", visit)
    monkeypatch.setattr(node_checks, "admit_witness", admit)
    return events


def _check_readers(pair, events, *, limits=InspectionLimits(), status="checked", spent=None):
    """Require fresh checks on direct inspection, pinned retrieval and publication."""
    report = workflow.inspect_run(pair.program, pair.run, limits=limits)
    assert report["status"] == status, report
    assert report["program"] == pair.pin
    assert report["relations"] == []
    usage = report["reader_usage"]
    assert (usage["artifact_bytes"], usage["certificates"]) == (spent or (pair.size, 2))
    expected = ["code", "first", X3, "second"]
    if status == "checked":
        assert report["claims"] == [_claim("first", X3), _claim("second", pair.second)]
        expected.append(pair.second)
    else:
        assert report["claims"] == []
        if status == "invalid_record":
            assert report["reason"] == "stored witness differs from program input"
        elif limits.max_certificates == 1:
            assert "max_certificates" in report["reason"]
        else:
            assert "max_bytes" in report["reason"]
            expected = ["code"] if pair.second == X3 else ["code", "first", X3]

    def check_events():
        assert events == expected
        events.clear()

    check_events()
    payload = _bundle(pair.program, pair.run)
    key = _key(payload)
    store = Mock()
    store.fetch.return_value = payload
    policy = ArchiveLimits(inspection=limits)
    if status == "checked":
        result = retrieve(store, key, expected_program=pair.pin, limits=policy)
        assert result["inspection"] == report
        check_events()
        store.save.return_value = True
        receipt = publish(pair.program, pair.run, store, limits=policy)
        assert receipt == {"bundle_id": key, "inserted": True, "inspection": report}
        store.save.assert_called_once_with(key, payload)
    else:
        with pytest.raises(ArchiveRefused) as refused:
            retrieve(store, key, expected_program=pair.pin, limits=policy)
        assert refused.value.inspection == report
        check_events()
        with pytest.raises(ArchiveRefused) as refused:
            publish(pair.program, pair.run, store, limits=policy)
        assert refused.value.inspection == report
        store.save.assert_not_called()
    check_events()
    return report


@pytest.mark.parametrize("resource, shortfall", [
    pytest.param("cert", 0, id="cert"), pytest.param("cert", 1, id="cert-short"),
    pytest.param("bytes", 0, id="bytes"), pytest.param("bytes", 1, id="bytes-short"),
])
@pytest.mark.parametrize("second, byte_refusal", [(X3, (176, 0)), (X6, (531, 1))], ids=["33", "36"])
def test_import_limits(monkeypatch, second, byte_refusal, resource, shortfall):
    pair = _execute_pair(second)
    events = _guard_reads(monkeypatch, pair.program)
    if resource == "cert":
        limits = InspectionLimits(max_certificates=2 - shortfall)
        partial = (pair.size, 1)
    else:
        limits = InspectionLimits(artifacts=ImportLimits(max_bytes=pair.size - shortfall))
        partial = byte_refusal
    if shortfall:
        _check_readers(pair, events, limits=limits, status="budget_exhausted", spent=partial)
    else:
        _check_readers(pair, events, limits=limits)


@pytest.mark.parametrize("second", [X6, Z2], ids=["dual", "sector"])
def test_resealed_substitution(monkeypatch, second):
    pair = _execute_pair(second)
    events = _guard_reads(monkeypatch, pair.program)
    _check_readers(pair, events)

    changed = deepcopy(pair.run)
    first, old = changed["outputs"]["first"], changed["outputs"]["second"]
    del changed["artifacts"][old]
    changed["trace"][-1]["output"] = changed["outputs"]["second"] = first
    payload = _bundle(pair.program, changed)
    stale = _key(_bundle(pair.program, pair.run))
    assert _key(payload) != stale
    reader = Mock()
    reader.fetch.return_value = payload
    with pytest.raises(EvidenceStoreError, match="content identity"):
        retrieve(reader, stale, expected_program=pair.pin)
    assert events == []

    # Charge before declaration equality, then check parity only on a match.
    forged = pair._replace(run=changed)
    _check_readers(forged, events, limits=InspectionLimits(max_certificates=1),
                   status="budget_exhausted", spent=(531, 1))
    _check_readers(forged, events, status="invalid_record", spent=(531, 2))


def test_archive_admission(monkeypatch):
    pair = _execute_pair(X6)
    events = _guard_reads(monkeypatch, pair.program)
    payload = _bundle(pair.program, pair.run)
    reader = Mock()
    reader.fetch.return_value = payload
    with pytest.raises(EvidenceStoreError, match="different program"):
        retrieve(reader, _key(payload), expected_program=_digest(_declaration(X3)))
    extra_lf = payload + b"\n"
    reader.fetch.return_value = extra_lf
    with pytest.raises(EvidenceStoreError, match="canonical JSON"):
        retrieve(reader, _key(extra_lf), expected_program=pair.pin)
    duplicate = payload[:-1] + b',"schema":"qeclang.evidence_bundle.v1"}'
    reader.fetch.return_value = duplicate
    with pytest.raises(ValueError, match="duplicate JSON object key"):
        retrieve(reader, _key(duplicate), expected_program=pair.pin)
    assert events == []


def test_runtime_and_replay(monkeypatch):
    pair = _execute_pair(X6)
    changed = deepcopy(pair.run)
    changed["runtime"]["python_version"] = "other"
    assert workflow.replay(pair.program, pair.run)
    assert not workflow.replay(pair.program, changed)
    events = _guard_reads(monkeypatch, pair.program)
    before = _check_readers(pair, events)
    assert _check_readers(pair._replace(run=changed), events) == before


def test_generated_witness_allows_alternate_dual(monkeypatch):
    # css.witness binds the reported operator and bound but leaves the dual free.
    program = Program.from_dict({"schema": "qeclang.program.v1", "outputs": ["upper"], "nodes": [
        LITERAL,
        {"id": "search", "op": "css.distance", "inputs": ["code"],
         "params": {"sector": "x", "max_weight": 1, "max_candidates": 3}},
        {"id": "upper", "op": "css.witness", "inputs": ["code", "search"], "params": {}},
    ]})
    run = workflow.execute(program)
    assert run["status"] == "completed"
    old = run["artifacts"].pop(run["outputs"]["upper"])["payload"]
    assert old in (X3, X6)
    alternate = X6 if old == X3 else X3
    artifact = _artifact("witness", alternate)
    key = artifact["digest"]
    run["artifacts"][key] = artifact
    run["trace"][-1]["output"] = run["outputs"]["upper"] = key
    _guard_reads(monkeypatch, program)
    report = workflow.inspect_run(program, run)
    assert report["status"] == "checked", report
    assert report["claims"] == [_claim("upper", alternate)]
    assert report["reader_usage"]["certificates"] == 1
