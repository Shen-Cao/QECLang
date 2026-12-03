from copy import deepcopy
from dataclasses import replace
from pathlib import Path

import pytest

from qeclang.archive import InMemoryEvidenceStore, publish, retrieve
from qeclang.constructions.cyclic_components import factor_cyclic_components
from qeclang.constructions.lifted import LiftedProduct
from qeclang.constructions.records import load
from qeclang.experiments.study import _candidate
from qeclang.workflow import ExecutionLimits, InspectionLimits, Program, ProgramLimits, execute, inspect_run, replay
from qeclang.workflow.cyclic_component import component_program
from qeclang.workflow.import_artifact import ImportLimits

FIXTURE = Path(__file__).resolve().parents[2] / "examples" / "constructions" / "four_shifted_copies.json"


def test_component_lowering_composes_with_symbolic_rank_and_archive(monkeypatch):
    def forbid(*args, **kwargs):
        raise AssertionError("a symbolic lowering allocated physical checks")

    parent = load(FIXTURE)
    factor = factor_cyclic_components(parent)["certificate"]
    data = component_program(parent, factor)
    data["nodes"].append({"id": "rank", "op": "lift.parameters", "inputs": ["component"],
                          "params": {"backend": "polynomial", "max_steps": 100_000, "record_operations": True}})
    data["outputs"].append("rank")
    plan = Program.from_dict(data)
    monkeypatch.setattr(LiftedProduct, "lower", forbid)
    monkeypatch.setattr(LiftedProduct, "sparse_checks", forbid)
    limits = ExecutionLimits(max_axis=0, max_matrix_bits=0, max_optional_checks=0)
    run = execute(plan, limits=limits, verify_relations=False)
    assert run["status"] == "completed" and replay(plan, run, limits=limits, verify_relations=False)
    checked = inspect_run(plan, run)
    assert checked["status"] == "checked"
    relation, = checked["relations"]
    assert relation["copies"] == 4 and relation["component_construction"] == factor["child"]
    assert relation["target"] == run["outputs"]["component"]
    assert any(c["predicate"] == "logical_dimension" and c["value"] == 4 and c["source"] == factor["child"]
               for c in checked["claims"])
    store = InMemoryEvidenceStore()
    receipt = publish(plan, run, store)
    assert retrieve(store, receipt["bundle_id"])["inspection"]["relations"] == checked["relations"]


def test_direct_sum_is_mandatory_and_reader_rejects_a_different_child(monkeypatch):
    parent = load(FIXTURE)
    cert = factor_cyclic_components(parent)["certificate"]
    altered = {**cert, "origin_b": cert["origin_b"]+1}
    wrong = Program.from_dict(component_program(parent, altered))
    assert execute(wrong, verify_relations=False)["status"] == "verification_failed"
    program = Program.from_dict(component_program(parent, cert))
    low = execute(program, limits=ExecutionLimits(max_lift_comparison_units=0))
    assert low["status"] == "budget_exhausted" and "component" not in low["outputs"]
    assert inspect_run(program, low, allow_prefix=True)["status"] == "checked_prefix"
    forged = deepcopy(low)
    forged["trace"][-1]["resource"] = "binomial_verification"
    assert inspect_run(program, forged, allow_prefix=True)["status"] == "invalid_record"
    run = execute(program)
    assert inspect_run(program, run, limits=InspectionLimits(max_lift_comparison_units=0))["status"] == "budget_exhausted"
    assert inspect_run(program, run, limits=InspectionLimits(max_relation_checks=0))["status"] == "budget_exhausted"
    import qeclang.workflow.cyclic_component as op
    monkeypatch.setattr(op, "execute_component", lambda *args: _candidate([0, 1], [0, 2], 15))
    replacement = execute(program)
    assert inspect_run(program, replacement)["status"] == "invalid_record"


def test_astronomical_parent_order_only_requires_symbolic_admission():
    copies = 1 << 150
    parent = _candidate([43+i*copies for i in (0, 13, 14)], [97+i*copies for i in (0, 1, 3, 4)], 15*copies)
    cert = factor_cyclic_components(parent)["certificate"]
    document = component_program(parent, cert)
    with pytest.raises(ValueError):
        Program.from_dict(document)
    policy = replace(ProgramLimits(), max_cyclic_order=15*copies, max_group_size=15*copies,
                     max_symbolic_sites=30*copies, max_integer_bits=256)
    program = Program.from_dict(document, limits=policy)
    run = execute(program, limits=ExecutionLimits(max_axis=0, max_matrix_bits=0))
    assert run["status"] == "completed"
    imports = ImportLimits(max_axis=0, max_matrix_bits=0, max_lift_group_size=15*copies, max_lift_sites=30*copies)
    checked = inspect_run(program, run, limits=InspectionLimits(artifacts=imports))
    assert checked["status"] == "checked" and checked["relations"][0]["copies"] == copies
