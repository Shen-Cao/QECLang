"""Physical exclusion and interval premises for scalar cyclic distances."""
from copy import deepcopy

import pytest

from qeclang.analysis.certificate_io import presentation_fingerprint
from qeclang.analysis.cyclic_quotient import certify_cyclic_quotient
from qeclang.analysis.low_weight import certify_low_weight, low_weight_id
from qeclang.analysis.syndrome_branch import certify_syndrome_branch
from qeclang.constructions import LiftedProduct
from qeclang.experiments.study import _candidate
from qeclang.workflow import ExecutionLimits, InspectionLimits, Program, ProgramLimits, execute, inspect_run, replay
from qeclang.workflow.artifacts import describe
from qeclang.workflow.cyclic.builder import cyclic_program
from qeclang.workflow.import_artifact import ImportLimits
from qeclang.workflow.json_input import JSONLimitExceeded
from qeclang.workflow.lift_relations import comparison_units


def node(name, op, *inputs, **params):
    return dict(id=name, op=op, inputs=list(inputs), params=params)


def base(lift):
    cert = certify_cyclic_quotient(lift)["certificate"]
    data = cyclic_program(lift, cert)
    data["nodes"].append(node("css", "lift.css", "source"))
    data["outputs"] = ["result"]
    return data


def exclusion(lift, *, sector="z", prove=certify_low_weight):
    data = base(lift)
    evidence = prove(lift.lower(), sector, 2)
    data["nodes"] += [node("proof", "css.import_exclusion", "css", record=evidence),
                      node("result", "lift.cyclic_exclusion", "source", "baseline", "css", "proof")]
    return data


@pytest.fixture
def degenerate():
    # Sites 0 and 3 have the same X syndrome. Their product is a Z stabilizer.
    return _candidate([0, 2, 3, 5], [0, 1], 6)


@pytest.mark.parametrize("sector", ["x", "z"])
@pytest.mark.parametrize("prove", [certify_low_weight, certify_syndrome_branch])
def test_one_physical_sector_closes_full_distance(degenerate, sector, prove):
    p = Program.from_dict(exclusion(degenerate, sector=sector, prove=prove))
    limits = ExecutionLimits(max_optional_checks=0, max_basis_bits=0, max_exclusion_steps=0)
    run = execute(p, limits=limits, verify_relations=False)
    assert run["status"] == "completed" and replay(p, run, limits=limits, verify_relations=False)
    assert run["trace"][3]["evidence"]["assurance"] == "relation_checked"
    inspected = inspect_run(p, run)
    assert inspected["status"] == "checked"
    claim = inspected["claims"][-1]
    assert (claim["sector"], claim["physical_sector"], claim["value"]) == ("pauli", sector, 3)
    assert claim["physical_source"] == presentation_fingerprint(degenerate.lower())
    assert claim["premise_nodes"] == ["source", "baseline", "css", "proof"]
    assert claim["source"] == inspected["claims"][0]["source"]
    assert inspected["reader_usage"]["relation_checks"] == 2


def test_one_expansion_verification_per_edge_even_when_artifacts_coincide(degenerate):
    data = exclusion(degenerate)
    nodes = data["nodes"]
    nodes.append(node("again", "lift.cyclic_exclusion", "source", "result", "css", "proof"))
    units = comparison_units(degenerate)
    p = Program.from_dict(data)
    limits = ExecutionLimits(max_lift_comparison_units=units)
    run = execute(p, limits=limits)
    spent = run["ledger"]["used"]
    assert run["status"] == "completed" and spent["lift_comparison_units"] == units
    assert spent["optional_checks"] == 0 and spent["transports"] == 2
    assert inspect_run(p, run)["reader_usage"]["lift_comparison_units"] == units
    nodes += [node("twin", "lift.css", "source"),
              node("second", "css.import_exclusion", "twin", **nodes[4]["params"]),
              node("end", "lift.cyclic_exclusion", "source", "again", "twin", "second")]
    p = Program.from_dict(data)
    run = execute(p, limits=limits, verify_relations=False)
    assert run["status"] == "budget_exhausted" and run["trace"][-1]["node"] == "twin"
    assert inspect_run(p, run, allow_prefix=True)["claims"][-1]["node"] == "again"
    full = execute(p)
    assert full["ledger"]["used"]["lift_comparison_units"] == 2 * units
    assert full["ledger"]["used"]["exclusion_verify_steps"] == 2 * spent["exclusion_verify_steps"]
    assert inspect_run(p, full, limits=InspectionLimits(max_lift_comparison_units=units))[
        "status"] == "budget_exhausted"


def test_only_consumed_expansions_are_mandatory_and_reserve_work_before_lowering(degenerate, monkeypatch):
    data = exclusion(degenerate)
    p = Program.from_dict(data)
    del data["nodes"][4:]
    data["outputs"] = ["css"]
    legacy = execute(Program.from_dict(data), verify_relations=False)
    assert legacy["trace"][-1]["evidence"]["assurance"] == "not_requested"

    def forbidden(*args, **kwargs):
        pytest.fail("allocated physical rows before reserving their check")

    monkeypatch.setattr(LiftedProduct, "lower", forbidden)
    limits = ExecutionLimits(max_lift_comparison_units=comparison_units(degenerate) - 1)
    short = execute(p, limits=limits, verify_relations=False)
    assert short["status"] == "budget_exhausted"
    assert short["trace"][-1]["resource"] == "lift_comparison_units"
    checked = inspect_run(p, short, allow_prefix=True)
    assert checked["status"] == "checked_prefix" and checked["claims"][-1]["node"] == "baseline"


def test_physical_evidence_retains_independent_json_and_arithmetic_caps(degenerate):
    data = exclusion(degenerate)
    with pytest.raises(JSONLimitExceeded):
        Program.from_dict(data, limits=ProgramLimits(max_bytes=500))
    p = Program.from_dict(data)
    run = execute(p)
    cost = run["ledger"]["used"]["exclusion_verify_steps"]
    size = sum(step["spent"]["artifact_bytes"] for step in run["trace"][:4])
    assert cost > 0
    for cap in (dict(max_exclusion_verify_steps=cost - 1), dict(max_exclusion_indices=0),
                dict(max_exclusion_bits=0), dict(max_artifact_bytes=size), dict(max_transports=0)):
        short = execute(p, limits=ExecutionLimits(**cap))
        assert short["status"] == "budget_exhausted" and short["outputs"] == {}
        assert inspect_run(p, short, allow_prefix=True)["status"] == "checked_prefix"
    for limits in (InspectionLimits(max_exclusion_verify_steps=cost - 1),
                   InspectionLimits(artifacts=ImportLimits(max_bytes=size)),
                   InspectionLimits(artifacts=ImportLimits(max_low_weight_indices=0)),
                   InspectionLimits(max_relation_checks=1)):
        refused = inspect_run(p, run, limits=limits)
        assert refused["status"] == "budget_exhausted" and not refused["claims"]


def test_no_logicals_cannot_be_upgraded_by_vacuous_exclusions():
    lift = _candidate([0], [0, 1], 6)
    p = Program.from_dict(exclusion(lift))
    run = execute(p)
    assert run["status"] == "verification_failed" and run["trace"][-1]["node"] == "result"
    assert "positive logical dimension" in run["trace"][-1]["reason"]
    prefix = inspect_run(p, run, allow_prefix=True)
    baseline = next(c for c in prefix["claims"] if c["node"] == "baseline")
    assert baseline["status"] == "no_logicals" and baseline["lower_bound"] is None


@pytest.mark.parametrize("bad", ["lift", "prior", "css", "physical", "producer", "params"])
def test_equal_data_is_insufficient_for_nominal_bindings(degenerate, bad):
    data = exclusion(degenerate)
    nodes = data["nodes"]
    lift, chart, prior, css, proof, bridge = nodes
    nodes[0:0] = [{**lift, "id": "s2"}, {**chart, "id": "ch2", "inputs": ["s2"]},
                  {**prior, "id": "b2", "inputs": ["s2", "ch2"]}]
    if bad == "lift":
        bridge["inputs"][0:2] = ["s2", "b2"]
    elif bad == "prior":
        bridge["inputs"][1] = "b2"
    elif bad == "css":
        nodes.insert(-2, node("copy", "css.permute", "css", permutation=list(range(12))))
        proof["inputs"] = ["copy"]
        bridge["inputs"][2] = "copy"
    elif bad == "physical":
        nodes.insert(-2, {**css, "id": "other"})
        proof["inputs"] = ["other"]
    elif bad == "producer":
        proof.update(op="css.exclude", params=dict(sector="z", through=2, max_steps=10000))
    else:
        bridge["params"]["through"] = 4
    with pytest.raises(ValueError):
        Program.from_dict(data)


def _replace(run, index, artifact):
    old, new = run["trace"][index]["output"], artifact["digest"]
    del run["artifacts"][old]
    run["artifacts"][new] = artifact
    run["trace"][index]["output"] = new
    for step in run["trace"]:
        step["inputs"] = [new if ref == old else ref for ref in step["inputs"]]
    run["outputs"] = {name: new if key == old else key for name, key in run["outputs"].items()}


def test_rehashed_physical_rows_memberships_and_conclusion_fail(degenerate, monkeypatch):
    data = exclusion(degenerate)
    p = Program.from_dict(data)
    run = execute(p)
    key = run["outputs"]["result"]
    altered = {**run["artifacts"][key]["payload"], "lower_bound": 2, "upper_bound": 2, "distance": 2}
    forged = deepcopy(run)
    _replace(forged, -1, describe("cyclic_distance_claim", altered))
    assert inspect_run(p, forged)["status"] == "invalid_record"
    record = data["nodes"][4]["params"]["record"]
    record["memberships"][0] = []
    record["record_id"] = low_weight_id(record)
    bad = Program.from_dict(data)
    assert execute(bad, verify_relations=False)["status"] == "verification_failed"
    forged = deepcopy(run)
    _replace(forged, 4, describe("exclusion", record))
    forged["program"] = bad.fingerprint()
    assert inspect_run(bad, forged)["status"] == "invalid_record"
    wrong = _candidate([0, 1], [0, 2, 3, 5], 6).lower()
    _replace(run, 3, describe("css", wrong))
    assert inspect_run(p, run)["status"] == "invalid_record"
    monkeypatch.setattr(LiftedProduct, "lower", lambda *args, **kwargs: wrong)
    failed = execute(p, verify_relations=False)
    assert failed["status"] == "verification_failed" and failed["trace"][-1]["node"] == "css"
