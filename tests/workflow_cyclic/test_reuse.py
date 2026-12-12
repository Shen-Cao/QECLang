from dataclasses import replace
import json

import pytest

from qeclang.analysis.binomial_distance import certify_binomial_distance
from qeclang.analysis.cyclic_quotient import certify_cyclic_quotient, chart, synthesize_cyclic_logical
from qeclang.analysis.cyclic_quotient.distance import certify_cyclic_distance
from qeclang.analysis.cyclic_quotient.low_weight import certify_cyclic_low_weight, producer
from qeclang.analysis.cyclic_quotient.trellis import forward
from qeclang.archive import ArchiveLimits, ArchiveRefused, InMemoryEvidenceStore, bundle_id, publish
from qeclang.archive.cyclic_reuse import make_cyclic_reuse_program
from qeclang.archive.protocol import EvidenceStoreLimitExceeded
from qeclang.constructions import LiftedProduct
from qeclang.constructions.cyclic_components import check_cyclic_components, factor_cyclic_components
from qeclang.constructions.records import canonical_json, fingerprint, to_dict
from qeclang.experiments.study import _candidate
from qeclang.workflow import (
    CyclicExecutionLimits, CyclicInspectionLimits, ExecutionLimits, InspectionLimits, Program,
    execute, inspect_run,
)
from qeclang.workflow.cyclic.builder import cyclic_program


def _parent(copies, b=(0, 1, 3, 4)):
    lift = _candidate([1 + copies*i for i in (0, 13, 14)], [2 + copies*i for i in b], copies*15)
    return lift, factor_cyclic_components(lift)["certificate"]


def _archive(*, prefix=False):
    lift = _candidate([0, 13, 14], [0, 1, 3, 4], 15)
    cert = certify_cyclic_quotient(lift)["certificate"]
    records = [synthesize_cyclic_logical(lift, cert, sector="x", coordinates=["0x1", "0x0"]),
               certify_cyclic_low_weight(lift, cert), certify_cyclic_distance(lift, cert)]
    parent, factor = _parent(4)
    program = Program.from_dict(cyclic_program(parent, cert, records, component_certificate=factor))
    run = execute(program, limits=CyclicExecutionLimits(max_cyclic_transitions=0) if prefix else ExecutionLimits())
    assert run["status"] == ("budget_exhausted" if prefix else "completed")
    store = InMemoryEvidenceStore()
    entry = publish(program, run, store, allow_prefix=prefix)
    return store, entry["bundle_id"], entry["inspection"]["reader_usage"]["lift_comparison_units"]


def _verified(program):
    run = execute(program, limits=ExecutionLimits(max_axis=0, max_matrix_bits=0, max_candidates=0))
    assert run["status"] == "completed"
    review = inspect_run(program, run)
    assert review["status"] == "checked"
    return review["claims"][-1]


def test_rebind_shared_child_graph_once_without_search_or_storage_writes(monkeypatch):
    store, key, _ = _archive()
    target, factor = _parent(9)

    def forbid(*args, **kwargs):
        pytest.fail("unexpected producer, binary expansion or storage write")

    monkeypatch.setattr(InMemoryEvidenceStore, "save", forbid)
    monkeypatch.setattr(chart, "_produce_sector", forbid)
    monkeypatch.setattr(producer, "representatives", forbid)
    monkeypatch.setattr(forward, "solve", forbid)
    monkeypatch.setattr(LiftedProduct, "lower", forbid)
    for index in (1, 2):
        program = make_cyclic_reuse_program(store, key, f"join_{index}", target, factor)
        ops = [n.op for n in program.nodes]
        assert ops.count("lift.literal") == ops.count("lift.import_cyclic_chart") == 1
        assert ops.count("lift.cyclic_intersection") == index + 1
        assert ops.count("lift.cyclic_transport") == 1
        assert ("lift.import_cyclic_distance" in ops) == (index == 2)
        claim = _verified(program)
        assert (claim["n"], claim["k"], claim["distance"]) == (270, 36, 3)
        assert claim["source"] == fingerprint(target) and claim["component_source"] == factor["child"]
    baseline = _verified(make_cyclic_reuse_program(store, key, "baseline", target, factor))
    assert (baseline["lower_bound"], baseline["upper_bound"], baseline["status"]) == (1, 3, "bounded")


def test_literal_binomial_child_uses_only_lattice_premises():
    lift = _candidate([0, 1], [0, 5], 13)
    cert = certify_binomial_distance(lift)["certificate"]
    data = {"schema": "qeclang.program.v1", "nodes": [
        dict(id="parent", op="lift.literal", inputs=[], params={"construction": to_dict(lift)}),
        dict(id="component", op="lift.import_binomial_distance", inputs=["parent"],
             params={"certificate": cert}),
        dict(id="transport", op="lift.cyclic_from_binomial", inputs=["parent", "component"], params={}),
    ], "outputs": ["transport"]}
    source = Program.from_dict(data)
    store = InMemoryEvidenceStore()
    key = publish(source, execute(source), store)["bundle_id"]
    target = _candidate([1, 7], [2, 32], 78)
    factor = factor_cyclic_components(target)["certificate"]
    program = make_cyclic_reuse_program(store, key, "transport", target, factor)
    claim = _verified(program)
    assert (claim["n"], claim["k"], claim["distance"]) == (156, 12, 5)


def test_foreign_factor_transport_ancestry_and_wrong_node_types():
    store, key, _ = _archive()
    target, factor = _parent(5)
    other, foreign = _parent(5, b=(0, 1, 3, 5))
    with pytest.raises(ValueError, match="target component differs"):
        make_cyclic_reuse_program(store, key, "join_1", other, foreign)
    with pytest.raises(ValueError, match="does not bind"):
        make_cyclic_reuse_program(store, key, "join_1", target, foreign)
    for node in ("chart", "transport", "missing"):
        with pytest.raises(ValueError):
            make_cyclic_reuse_program(store, key, node, target, factor)


def test_prefix_requires_opt_in_and_rejects_unfinished_claims():
    store, key, _ = _archive(prefix=True)
    target, factor = _parent(3)
    with pytest.raises(ArchiveRefused):
        make_cyclic_reuse_program(store, key, "join_1", target, factor)
    program = make_cyclic_reuse_program(store, key, "join_1", target, factor, allow_prefix=True)
    assert _verified(program)["distance"] == 3
    for name in ("proof_2", "join_2"):
        with pytest.raises(ValueError, match="prefix"):
            make_cyclic_reuse_program(store, key, name, target, factor, allow_prefix=True)


def test_reader_policy_covers_retrieval_and_target_relation():
    store, key, spent = _archive()
    target, factor = _parent(5)
    args = store, key, "join_2", target, factor
    strict = ArchiveLimits(inspection=CyclicInspectionLimits(max_cyclic_transitions=0))
    with pytest.raises(ArchiveRefused) as error:
        make_cyclic_reuse_program(*args, limits=strict)
    assert error.value.inspection["status"] == "budget_exhausted"
    with pytest.raises(EvidenceStoreLimitExceeded, match="relation checks"):
        make_cyclic_reuse_program(*args, limits=ArchiveLimits(inspection=InspectionLimits(max_relation_checks=2)))
    total = spent + check_cyclic_components(target, factor)["steps"]
    for cap in (total - 1, total):
        limits = ArchiveLimits(inspection=InspectionLimits(max_lift_comparison_units=cap))
        if cap == total:
            assert _verified(make_cyclic_reuse_program(*args, limits=limits))["distance"] == 3
        else:
            with pytest.raises(EvidenceStoreLimitExceeded):
                make_cyclic_reuse_program(*args, limits=limits)
    policy = InspectionLimits()
    small = replace(policy, artifacts=replace(policy.artifacts, max_lift_sites=target.n - 1))
    with pytest.raises(EvidenceStoreLimitExceeded):
        make_cyclic_reuse_program(*args, limits=ArchiveLimits(inspection=small))


def test_rehashed_proof_with_matching_program_identity_still_requires_verification():
    store, key, _ = _archive()
    payload = json.loads(store.fetch(key))
    node = next(n for n in payload["program"]["nodes"] if n["id"] == "proof_2")
    node["params"]["record"]["orbits"][0]["period"] = 15
    payload["run"]["program"] = Program.from_dict(payload["program"]).fingerprint()
    encoded = canonical_json(payload).encode("ascii")
    forged = bundle_id(encoded)
    store.save(forged, encoded)
    with pytest.raises(ArchiveRefused) as error:
        make_cyclic_reuse_program(store, forged, "join_2", *_parent(7))
    assert error.value.inspection["status"] == "invalid_record"
