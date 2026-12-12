from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from pathlib import Path

import pytest

from qeclang.algebra import BinaryMatrix
from qeclang.archive import ArchiveLimits, ArchiveRefused, InMemoryEvidenceStore, publish, retrieve
from qeclang.codes import CSSCode
from qeclang.constructions import steane
from qeclang.experiments.memory_pair import check_memory_pair, run_memory_pair
from qeclang.io import to_dict
from qeclang.workflow import (ExecutionLimits, MemoryExecutionLimits, MemoryInspectionLimits,
                              Program, execute, inspect_run, replay)
from qeclang.workflow.artifacts import describe
from qeclang.workflow.budget import MEMORY_COUNTERS
from qeclang.workflow.json_input import canonical_json


LEFT = steane()
RIGHT = CSSCode(LEFT.hx, BinaryMatrix((), 7))
REQUEST = dict(schema="qeclang.memory_pair.v1", seed=103, probability_ppm=300000,
               confidence_ppm=950000, iterations=2, osd_bits=24, trials=8,
               source=None, target={"max_weight": 3, "max_nodes": 12})


def program(*, receipt=None, copies=1):
    nodes = [dict(id=label, op="css.literal", inputs=[], params={"code": to_dict(code)})
             for label, code in (("a", LEFT), ("b", RIGHT))]
    params = {"request": REQUEST}
    if receipt is not None:
        params["receipt"] = receipt
    op = "css.memory_pair" if receipt is None else "css.import_memory_pair"
    rows = [dict(id=f"pair{i}", op=op, inputs=["a", "b"], params=params) for i in range(copies)]
    return Program.from_dict(dict(schema="qeclang.program.v1", nodes=nodes+rows, outputs=[r["id"] for r in rows]))


def _receipt(record):
    return record["artifacts"][record["outputs"]["pair0"]]["payload"]


def _forged(receipt):
    fields = {k: v for k, v in receipt.items() if k != "receipt_id"}
    fields["trace_sha256"] = "a"*64
    signed = b"qeclang.memory_pair_receipt.v1\0" + canonical_json(fields).encode()
    return {**fields, "receipt_id": sha256(signed).hexdigest()}


def test_measurement_and_verified_import_share_the_same_artifact():
    p = program()
    run = execute(p)
    assert run["status"] == "completed" and replay(p, run)
    assert _receipt(run) == run_memory_pair(LEFT, RIGHT, REQUEST)
    assert run["trace"][-1]["evidence"]["assurance"] == "producer_computed"
    imported = program(receipt=_receipt(run))
    reused = execute(imported, verify_relations=False)
    assert reused["outputs"] == run["outputs"]
    assert reused["trace"][-1]["evidence"]["assurance"] == "independently_checked"
    assert replay(imported, reused, verify_relations=False)
    assert not replay(imported, reused, verify_relations=True)
    check = inspect_run(imported, reused)
    assert check["status"] == "checked" and "population_performance" in check["unverified"]
    claim, = check["claims"]
    assert claim["scope"] == "fixed_sample" and claim["predicate"] == "paired_block_recovery"
    assert claim["statistics"] == check_memory_pair(LEFT, RIGHT, REQUEST, _receipt(run))["statistics"]
    assert claim["inputs"] == run["trace"][-1]["inputs"]
    assert claim["artifact"] == run["outputs"]["pair0"]
    assert check["reader_usage"]["certificates"] == 1


def test_inspection_ignores_reported_assurance_and_rechecks_every_claim(monkeypatch):
    from qeclang.workflow import memory_ops

    p = program()
    run = execute(p)
    run["trace"][-1]["evidence"] = {"assurance": "fake", "trials": 10000}
    run["ledger"]["used"]["memory_trials"] = 0
    monkeypatch.setattr(memory_ops, "run_memory_pair", lambda *a, **k: pytest.fail("producer invoked"))
    review = inspect_run(p, run)
    assert review["status"] == "checked" and review["claims"][0]["trials"] == REQUEST["trials"]
    assert review["reader_usage"]["memory_trials"] == REQUEST["trials"]
    for cap in ("max_certificates", "max_memory_total_nodes", "max_memory_trials"):
        denied = inspect_run(p, run, limits=MemoryInspectionLimits(**{cap: 0}))
        assert denied["status"] == "budget_exhausted" and denied["claims"] == []


def test_forged_trace_rejected_under_both_assurance_policies_and_inspection():
    p = program()
    run = execute(p)
    fake = _forged(_receipt(run))
    imported = program(receipt=fake)
    for verify in (True, False):
        stopped = execute(imported, verify_relations=verify)
        assert stopped["status"] == "verification_failed" and not stopped["outputs"]
        assert "replay" in stopped["trace"][-1]["reason"]
    old = run["outputs"]["pair0"]
    changed = describe("memory_pair", fake)
    del run["artifacts"][old]
    run["artifacts"][changed["digest"]] = changed
    run["outputs"]["pair0"] = run["trace"][-1]["output"] = changed["digest"]
    inspected = inspect_run(p, run)
    assert inspected["status"] == "invalid_record" and inspected["claims"] == []
    assert "replay" in inspected["reason"]


def test_receipt_does_not_transfer_across_same_shape_presentations():
    r = run_memory_pair(LEFT, RIGHT, REQUEST)
    changed = program(receipt=r).to_dict()
    changed["nodes"][0]["params"]["code"]["hx"].reverse()
    p = Program.from_dict(changed)
    assert execute(p, verify_relations=False)["status"] == "verification_failed"


def test_changed_import_premise_cannot_borrow_a_valid_saved_measurement():
    p = program()
    run = execute(p)
    other = program(receipt=_forged(_receipt(run)))
    altered = deepcopy(run)
    altered["program"] = other.fingerprint()
    altered["trace"][-1]["op"] = "css.import_memory_pair"
    review = inspect_run(other, altered)
    assert review["status"] == "invalid_record" and "supplied receipt" in review["reason"]


def test_deduplication_preserves_cumulative_charges_and_prefix_boundaries():
    p = program(copies=2)
    full = execute(p)
    assert full["outputs"]["pair0"] == full["outputs"]["pair1"]
    assert len(full["artifacts"]) == 3
    checked = inspect_run(p, full)
    assert checked["status"] == "checked" and len(checked["claims"]) == 2
    for counter in MEMORY_COUNTERS:
        used = full["ledger"]["used"][counter]
        assert used == 2*full["trace"][-1]["spent"][counter] == checked["reader_usage"][counter] > 0
        policy = {"max_"+counter: used-1}
        limited = MemoryExecutionLimits(**policy)
        result = execute(p, limits=limited)
        assert result["status"] == "budget_exhausted" and result["trace"][-1]["resource"] == counter
        assert replay(p, result, limits=limited)
        assert set(result["outputs"]) == {"pair0"}
        prefix = inspect_run(p, result, allow_prefix=True)
        assert prefix["status"] == "checked_prefix"
        assert [c["node"] for c in prefix["claims"]] == ["pair0"]
        refused = inspect_run(p, full, limits=MemoryInspectionLimits(**policy))
        assert refused["status"] == "budget_exhausted" and not refused["claims"]


def test_per_operation_peaks_and_reader_refusals():
    p = program()
    full = execute(p)
    peaks = full["ledger"]["peak_requested"]
    assert peaks["memory_receipt_bytes"] == len(canonical_json(_receipt(full)))
    for field in ("iterations", "checks", "edges", "frame_bits", "branch_bits", "osd_bits", "receipt_bytes"):
        name = "memory_"+field
        policy = {"max_"+name: peaks[name]-1}
        stop = execute(p, limits=MemoryExecutionLimits(**policy))
        assert stop["status"] == "budget_exhausted" and stop["trace"][-1]["resource"] == name
        assert not stop["outputs"]
        refused = inspect_run(p, full, limits=MemoryInspectionLimits(**policy))
        assert refused["status"] == "budget_exhausted" and not refused["claims"]


def test_archive_round_trip_obeys_fresh_experiment_ceilings():
    p = program()
    store = InMemoryEvidenceStore()
    published = publish(p, execute(p), store)
    read = retrieve(store, published["bundle_id"], expected_program=p.fingerprint())
    assert read["inspection"]["claims"] == published["inspection"]["claims"]
    policy = ArchiveLimits(inspection=MemoryInspectionLimits(max_memory_trials=0))
    with pytest.raises(ArchiveRefused) as refusal:
        retrieve(store, published["bundle_id"], limits=policy)
    assert refusal.value.inspection["status"] == "budget_exhausted"


def test_existing_exact_distance_program_can_also_measure_block_recovery():
    example = Path(__file__).parents[2]/"examples/programs/exact_steane.json"
    data = Program.load(example).to_dict()
    data["nodes"].append(dict(id="paired", op="css.memory_pair", inputs=["code", "code"],
                              params={"request": REQUEST}))
    data["outputs"].append("paired")
    p = Program.from_dict(data)
    run = execute(p, limits=replace(ExecutionLimits(), max_optional_checks=0))
    assert run["status"] == "completed"
    checked = inspect_run(p, run)
    assert checked["status"] == "checked", checked
    assert {"paired_block_recovery", "logical_distance"} <= {c["predicate"] for c in checked["claims"]}
