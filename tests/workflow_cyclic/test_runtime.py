"""Whole-program controls for mandatory imports, intersections and transport."""
from copy import deepcopy
from dataclasses import replace

import pytest

from qeclang.analysis.binomial_distance import certify_binomial_distance
from qeclang.analysis.cyclic_quotient import certify_cyclic_quotient, synthesize_cyclic_logical
from qeclang.analysis.cyclic_quotient.distance import certify_cyclic_distance
from qeclang.analysis.cyclic_quotient.distance.materialize import materialize_cyclic_distance_witness
from qeclang.analysis.cyclic_quotient.low_weight import certify_cyclic_low_weight
from qeclang.constructions import LiftedProduct
from qeclang.constructions.cyclic_components import factor_cyclic_components
from qeclang.constructions.records import fingerprint, to_dict
from qeclang.experiments.study import _candidate
from qeclang.workflow import (
    CyclicExecutionLimits, CyclicInspectionLimits, ExecutionLimits, InspectionLimits,
    Program, ProgramLimits, execute, inspect_run, replay,
)
from qeclang.workflow.artifacts import describe
from qeclang.workflow.cyclic.builder import cyclic_program
from qeclang.workflow.import_artifact import ImportLimits
from qeclang.workflow.json_input import JSONLimitExceeded


def _output(run):
    digest, = run["outputs"].values()
    return run["artifacts"][digest]["payload"]


@pytest.fixture(scope="module")
def evidence():
    lift = _candidate([0, 4, 5], [0, 1, 3, 4], 6)
    cert = certify_cyclic_quotient(lift)["certificate"]
    orbit = certify_cyclic_distance(lift, cert)
    low = certify_cyclic_low_weight(lift, cert, through=1)
    witness = materialize_cyclic_distance_witness(lift, orbit)
    return lift, cert, low, witness, orbit


def test_join_closes_distance_without_orbit_replay(evidence):
    lift, cert, low, witness, _ = evidence
    p = Program.from_dict(cyclic_program(lift, cert, [low, witness]))
    run = execute(p, verify_relations=False, limits=CyclicExecutionLimits(max_cyclic_transitions=0))
    assert run["status"] == "completed" and _output(run)["distance"] == 2
    review = inspect_run(p, run)
    assert review["status"] == "checked"
    claims = {c["node"]: c for c in review["claims"]}
    assert [(claims[i]["lower_bound"], claims[i]["upper_bound"])
            for i in ("baseline", "proof_0", "proof_1", "join_1")] == [(1, 3), (2, 3), (1, 2), (2, 2)]
    assert claims["join_1"]["premise_nodes"] == ["source", "join_0", "proof_1"]
    assert review["reader_usage"]["cyclic_transitions"] == 0


def test_repeated_digest_still_requires_every_import(evidence):
    lift, cert, _, _, orbit = evidence
    document = cyclic_program(lift, cert, [orbit, orbit])
    p = Program.from_dict(document)
    run = execute(p)
    assert replay(p, run)
    first, second = run["trace"][3], run["trace"][5]
    assert first["output"] == second["output"] == run["outputs"]["join_1"]
    assert first["spent"]["cyclic_transitions"] == second["spent"]["cyclic_transitions"] > 0
    assert second["spent"]["artifact_bytes"] == 0
    document["nodes"][5]["params"]["record"]["winner"]["boundary_multiplier"] = "0x0"
    altered = Program.from_dict(document)
    assert execute(altered, verify_relations=False)["status"] == "verification_failed"
    run["program"] = altered.fingerprint()
    rejected = inspect_run(altered, run)
    assert rejected["status"] == "invalid_record" and rejected["claims"] == []


@pytest.mark.parametrize("resource", [
    "cyclic_algebra_steps", "cyclic_transitions", "cyclic_state_visits", "cyclic_orbit_steps",
])
def test_cumulative_caps_apply_to_prefix_and_failures(resource, evidence):
    lift, cert, _, _, orbit = evidence
    p = Program.from_dict(cyclic_program(lift, cert, [orbit, orbit]))
    run = execute(p)
    cap = run["ledger"]["used"][resource] - 1
    limits = CyclicExecutionLimits(**{"max_" + resource: cap})
    short = execute(p, limits=limits)
    assert short["status"] == "budget_exhausted" and short["outputs"] == {}
    assert short["trace"][-1]["node"] == "proof_1"
    assert short["trace"][-1]["resource"] == "cyclic_verification"
    assert short["ledger"]["used"][resource] <= cap and replay(p, short, limits=limits)
    assert inspect_run(p, short)["status"] == "unsupported"
    partial = inspect_run(p, short, allow_prefix=True)
    assert partial["status"] == "checked_prefix" and partial["claims"][-1]["node"] == "join_0"
    assert partial["claims"][-1]["distance"] == 2
    review = inspect_run(p, run, limits=CyclicInspectionLimits(**{"max_" + resource: cap}))
    assert review["status"] == "budget_exhausted" and not review["claims"]
    assert review["reader_usage"][resource] <= cap


def test_huge_parent_requires_no_binary_budget(monkeypatch):
    copies = 2**1024
    parent = _candidate([43+i*copies for i in (0, 13, 14)], [97+i*copies for i in (0, 1, 3, 4)], 15*copies)
    factor = factor_cyclic_components(parent)["certificate"]
    child = _candidate([0, 13, 14], [0, 1, 3, 4], 15)
    cert = certify_cyclic_quotient(child)["certificate"]
    low = certify_cyclic_low_weight(child, cert)
    policy = ProgramLimits(max_cyclic_order=15*copies, max_group_size=15*copies,
                           max_symbolic_sites=30*copies, max_integer_bits=2048)
    p = Program.from_dict(cyclic_program(parent, cert, [low], component_certificate=factor,
                                         limits=policy), limits=policy)

    def forbidden(*args, **kwargs):
        pytest.fail("unexpected binary expansion")

    for name in ("lower", "sparse_checks", "symbolic_checks"):
        monkeypatch.setattr(LiftedProduct, name, forbidden)
    execution = ExecutionLimits(max_lift_degree=15, max_axis=0, max_matrix_bits=0, max_candidates=0)
    run = execute(p, limits=execution, verify_relations=False)
    assert run["status"] == "completed" and _output(run)["k"] == 4*copies
    assert replay(p, run, limits=execution, verify_relations=False)
    reader = InspectionLimits(max_lift_degree=15, artifacts=ImportLimits(
        max_axis=0, max_matrix_bits=0, max_lift_sites=30*copies, max_lift_group_size=15*copies))
    proof = inspect_run(p, run, limits=reader)
    assert proof["status"] == "checked"
    claim = proof["claims"][-1]
    assert claim["source"] == fingerprint(parent) and claim["component_source"] == fingerprint(child)
    assert (claim["n"], claim["k"], claim["copies"], claim["distance"]) == (30*copies, 4*copies, copies, 3)
    assert inspect_run(p, run, limits=replace(reader, max_relation_checks=1))["status"] == "budget_exhausted"
    assert execute(p, limits=replace(execution, max_transports=0))["status"] == "budget_exhausted"

    altered = describe("cyclic_distance_claim", {**_output(run), "distance": 2, "upper_bound": 2, "lower_bound": 2})
    del run["artifacts"][run["outputs"]["transport"]]
    run["trace"][-1]["output"] = run["outputs"]["transport"] = altered["digest"]
    run["artifacts"][altered["digest"]] = altered
    assert inspect_run(p, run, limits=reader)["status"] == "invalid_record"


def test_binomial_path_needs_no_chart():
    child = _candidate([0, 1], [0, 5], 13)
    cert = certify_binomial_distance(child)["certificate"]
    parent = _candidate([1, 7], [2, 32], 78)
    factor = factor_cyclic_components(parent)["certificate"]
    doc = {"schema": "qeclang.program.v1", "nodes": [
        dict(id="parent", op="lift.literal", inputs=[], params={"construction": to_dict(parent)}),
        dict(id="child", op="lift.cyclic_component", inputs=["parent"], params={"certificate": factor}),
        dict(id="period", op="lift.import_binomial_distance", inputs=["child"], params={"certificate": cert}),
        dict(id="claim", op="lift.cyclic_from_binomial", inputs=["child", "period"], params={}),
        dict(id="sum", op="lift.cyclic_transport", inputs=["parent", "child", "claim"], params={}),
    ], "outputs": ["sum"]}
    p = Program.from_dict(doc)
    run = execute(p, limits=CyclicExecutionLimits(max_lift_degree=0, max_cyclic_algebra_steps=0))
    result = inspect_run(p, run, limits=CyclicInspectionLimits(max_cyclic_algebra_steps=0))
    assert result["status"] == "checked"
    fact = result["claims"][-1]
    assert (fact["n"], fact["k"], fact["distance"]) == (156, 12, 5)


def test_builder_rejects_foreign_chart_and_mutable_inputs(evidence):
    lift, cert, low, _, _ = evidence
    wrong = deepcopy(low)
    wrong["chart_certificate"]["claim"]["k"] = 2
    with pytest.raises(ValueError, match="same canonical chart"):
        cyclic_program(lift, cert, [wrong])
    with pytest.raises(JSONLimitExceeded):
        cyclic_program(lift, cert, [low], limits=ProgramLimits(max_nodes=4))
    with pytest.raises(ValueError, match="unsupported standalone"):
        cyclic_program(lift, cert, [{"schema": "other"}])
    row = deepcopy(low)
    data = cyclic_program(lift, cert, [row])
    row["proof"].clear()
    assert execute(Program.from_dict(data))["status"] == "completed"


def test_logical_upper_can_use_shorter_partner(evidence):
    lift, cert, *_ = evidence
    record = synthesize_cyclic_logical(lift, cert, sector="z", coordinates=["0x1", "0x0"])
    p = Program.from_dict(cyclic_program(lift, cert, [record]))
    proof = inspect_run(p, execute(p))["claims"][-2]
    assert proof["upper_bound"] == record["dual_weight"] < record["weight"]


def test_builder_preflights_before_serializing_large_seeds(monkeypatch, evidence):
    from qeclang.workflow.cyclic import builder

    def forbidden(*args, **kwargs):
        pytest.fail("attempted to serialize a source before checking its limits")

    lift, chart, *_ = evidence
    monkeypatch.setattr(builder, "to_dict", forbidden)
    for policy in (ProgramLimits(max_nodes=0), ProgramLimits(max_seed_terms=1),
                   ProgramLimits(max_group_size=1), ProgramLimits(max_integer_bits=1)):
        with pytest.raises(JSONLimitExceeded):
            cyclic_program(lift, chart, limits=policy)
