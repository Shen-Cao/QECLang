from copy import deepcopy

import pytest

from qeclang.algebra import BinaryMatrix as B
from qeclang.analysis.certificate_io import certificate_record, presentation_fingerprint
from qeclang.analysis.certificates import certify_css_logical
from qeclang.archive import InMemoryEvidenceStore, publish
from qeclang.archive.distance_reuse import make_distance_reuse_program
from qeclang.codes import CSSCode
from qeclang.constructions import steane
from qeclang.io import to_dict
from qeclang.workflow import ExecutionLimits, InspectionLimits, Program, execute, inspect_run
from qeclang.workflow.artifacts import describe
from qeclang.workflow.row_equivalence import row_maps


def program_for(code, operators, *, excluded=()):
    nodes = [dict(id="code", op="css.literal", inputs=[], params={"code": to_dict(code)})]
    for sector, operator in operators.items():
        cert = certificate_record(code, certify_css_logical(code, sector, operator))
        nodes.append(dict(id=f"{sector}_upper", op="css.import_witness", inputs=["code"],
                          params={"certificate": cert}))
        if sector in excluded:
            nodes.append(dict(id=f"{sector}_exclude", op="css.exclude", inputs=["code"],
                              params={"sector": sector, "through": 2, "max_steps": 10000}))
            nodes.append(dict(id=f"{sector}_distance", op="css.combine_distance",
                              inputs=["code", f"{sector}_exclude", f"{sector}_upper"], params={}))
        else:
            nodes.append(dict(id=f"{sector}_distance", op="css.witness_distance",
                              inputs=["code", f"{sector}_upper"], params={}))
    if set(operators) == {"x", "z"}:
        nodes.append(dict(id="distance", op="css.full_distance",
                          inputs=["code", "x_distance", "z_distance"], params={}))
    return Program.from_dict({"schema": "qeclang.program.v1", "nodes": nodes,
                              "outputs": [nodes[-1]["id"]]})


def value(run, name):
    step = next(step for step in run["trace"] if step["node"] == name)
    return run["artifacts"][step["output"]]["payload"]


def replace_output(run, identifier, payload):
    step = next(step for step in run["trace"] if step["node"] == identifier)
    old = step["output"]
    artifact = describe("distance_claim", payload)
    key = artifact["digest"]
    run["artifacts"].pop(old)
    run["artifacts"][key] = artifact
    for item in run["trace"]:
        item["inputs"] = [key if ref == old else ref for ref in item["inputs"]]
        if item["output"] == old:
            item["output"] = key
    run["outputs"] = {name: key if ref == old else ref for name, ref in run["outputs"].items()}


@pytest.mark.parametrize("sector", ["x", "z"])
def test_witness_only_interval_is_finite_and_keeps_evidence_digest(sector):
    code = steane()
    program = program_for(code, {sector: 127})
    run = execute(program, verify_relations=False,
                  limits=ExecutionLimits(max_candidates=0, max_basis_bits=0,
                                         max_exclusion_steps=0, max_exclusion_verify_steps=0))
    assert run["status"] == "completed"
    claim = value(run, f"{sector}_distance")
    assert (claim["lower_bound"], claim["upper_bound"], claim["status"]) == (1, 7, "bounded")
    assert run["trace"][-1]["evidence"]["assurance"] == "independently_checked"
    review = inspect_run(program, run)
    derived = next(item for item in review["claims"] if item["node"] == f"{sector}_distance")
    upper_step = next(item for item in run["trace"] if item["node"] == f"{sector}_upper")
    assert derived["premises"] == [upper_step["output"]]
    assert derived["source"] == presentation_fingerprint(code)
    assert derived["sector"] == sector and derived["value"] is None


def test_weight_one_witness_makes_exact_sector_and_full_distance_without_exclusion():
    code = CSSCode(B((), 1), B((), 1))
    program = program_for(code, {"x": 1, "z": 1})
    run = execute(program)
    review = inspect_run(program, run)
    assert review["status"] == "checked"
    full = value(run, "distance")
    assert (full["sector"], full["lower_bound"], full["upper_bound"], full["status"]) == ("pauli", 1, 1, "exact")
    assert review["claims"][-1]["value"] == 1
    assert not any(node.op == "css.exclude" for node in program.nodes)


def test_static_nominal_source_and_empty_params_are_required():
    code = steane()
    base = program_for(code, {"x": 7}).to_dict()
    altered = deepcopy(base)
    altered["nodes"][-1]["params"] = {"sector": "z"}
    with pytest.raises(ValueError):
        Program.from_dict(altered)
    altered = deepcopy(base)
    altered["nodes"].insert(1, {"id": "alias", "op": "css.literal", "inputs": [], "params": {"code": to_dict(code)}})
    altered["nodes"][-1]["inputs"][0] = "alias"
    with pytest.raises(ValueError, match="source-bound"):
        Program.from_dict(altered)
    altered = deepcopy(base)
    altered["nodes"][-1]["inputs"][1] = "code"
    with pytest.raises(ValueError, match="types"):
        Program.from_dict(altered)


def test_runtime_rechecks_nontriviality_even_if_prior_import_is_faulty(monkeypatch):
    import qeclang.workflow.reuse_ops as reuse

    raw = program_for(steane(), {"x": 7}).to_dict()
    raw["nodes"][1]["params"]["certificate"]["certificate"]["dual"] = "0x0"
    program = Program.from_dict(raw)
    monkeypatch.setattr(reuse, "admit_witness", lambda code, record: record)
    run = execute(program, verify_relations=False)
    assert run["status"] == "verification_failed"
    assert run["trace"][-1]["node"] == "x_distance"
    assert "x_distance" not in run["outputs"]


def test_no_finite_interval_for_a_stabilizer_operator_or_wrong_source():
    from qeclang.workflow.exclusion_ops import witness_interval
    from qeclang.workflow.relations import RelationError

    code = steane()
    cert = certificate_record(code, certify_css_logical(code, "x", 7))
    for changes in (("operator", hex(code.hx.rows[0])), ("weight", True)):
        bad = deepcopy(cert)
        bad["certificate"][changes[0]] = changes[1]
        with pytest.raises(RelationError):
            witness_interval(code, bad)
    bell = CSSCode(B((3,), 2), B((3,), 2))
    with pytest.raises(RelationError):
        witness_interval(bell, cert)


def test_standalone_inspector_rejects_rehashed_lower_or_sector_promotion(monkeypatch):
    import qeclang.workflow.exclusion_ops as exclusion

    program = program_for(steane(), {"x": 7})
    run = execute(program)
    monkeypatch.setattr(exclusion, "execute_exclusion", lambda *args, **kwargs: pytest.fail("inspector ran producer"))
    assert inspect_run(program, run)["status"] == "checked"
    for changes in ({"lower_bound": 2}, {"lower_bound": 3, "status": "exact"}, {"sector": "z"}):
        changed = deepcopy(run)
        replace_output(changed, "x_distance", {**value(changed, "x_distance"), **changes})
        review = inspect_run(program, changed)
        assert review["status"] == "invalid_record" and review["claims"] == []
    refused = inspect_run(program, run, limits=InspectionLimits(max_certificates=1))
    assert refused["status"] == "budget_exhausted" and not refused["claims"]


@pytest.mark.parametrize("selected", ["x_distance", "z_distance", "distance"])
def test_archive_reconstruction_handles_mixed_native_parents_without_search(selected, monkeypatch):
    source = steane()
    original = program_for(source, {"x": 127, "z": 7}, excluded=("z",))
    store = InMemoryEvidenceStore()
    key = publish(original, execute(original), store)["bundle_id"]
    target = CSSCode(B(source.hx.rows + (0,), source.n), B(tuple(reversed(source.hz.rows)), source.n))
    maps = row_maps(source, target)

    def forbidden(*args, **kwargs):
        raise AssertionError("witness-distance reuse must not produce/search/eliminate")

    import qeclang.analysis.low_weight as low
    import qeclang.workflow.operations as operations
    monkeypatch.setattr(low, "certify_low_weight", forbidden)
    monkeypatch.setattr(operations, "css_distance", forbidden)
    monkeypatch.setattr(operations, "certify_css_logical", forbidden)
    for method in ("rank", "solve", "row_basis", "nullspace"):
        monkeypatch.setattr(B, method, forbidden)
    reused = make_distance_reuse_program(store, key, selected, target,
                                         {"relation": "generator_spaces", "maps": maps})
    run = execute(reused, verify_relations=False, limits=ExecutionLimits(max_candidates=0,
                  max_basis_bits=0, max_exclusion_steps=0))
    review = inspect_run(reused, run)
    assert run["status"] == "completed" and review["status"] == "checked"
    final = value(run, "transported_distance")
    expected = {"x_distance": ("x", 1, 7, "bounded"), "z_distance": ("z", 3, 3, "exact"),
                "distance": ("pauli", 1, 3, "bounded")}[selected]
    assert tuple(final[key] for key in ("sector", "lower_bound", "upper_bound", "status")) == expected
    assert final["source"] == presentation_fingerprint(target)
    if selected != "z_distance":
        assert any(node.op == "css.witness_distance" for node in reused.nodes)
        assert all(node.id != "x_exclusion" for node in reused.nodes)


def test_witness_only_native_sector_is_directly_reusable_and_transport_ancestry_stays_refused():
    source = CSSCode(B((), 1), B((), 1))
    program = program_for(source, {"x": 1})
    store = InMemoryEvidenceStore()
    key = publish(program, execute(program), store)["bundle_id"]
    relation = {"relation": "permutation", "permutation": [0]}
    reused = make_distance_reuse_program(store, key, "x_distance", source, relation)
    run = execute(reused)
    assert inspect_run(reused, run)["claims"][-1]["value"] == 1
    second = publish(reused, run, store)["bundle_id"]
    with pytest.raises(ValueError, match="transported interval ancestry"):
        make_distance_reuse_program(store, second, "transported_distance", source, relation)
