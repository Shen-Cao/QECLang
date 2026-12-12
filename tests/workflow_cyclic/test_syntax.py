"""Cyclic program admission, nominal binding and data-only artifact controls."""
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from pathlib import Path

import pytest

from qeclang.analysis.binomial_distance import certify_binomial_distance
from qeclang.analysis.cyclic_quotient import (
    certify_cyclic_quotient, chart, synthesize_cyclic_logical,
)
from qeclang.analysis.cyclic_quotient.distance import certify_cyclic_distance
from qeclang.analysis.cyclic_quotient.distance.materialize import materialize_cyclic_distance_witness
from qeclang.analysis.cyclic_quotient.low_weight import certify_cyclic_low_weight
from qeclang.constructions.cyclic_components import factor_cyclic_components
from qeclang.constructions.records import load, to_dict
from qeclang.experiments.study import _candidate
from qeclang.workflow import Program
from qeclang.workflow.artifacts import ARTIFACT_SCHEMA, describe
from qeclang.workflow.cyclic.payload import CLAIM_SCHEMA
from qeclang.workflow.import_artifact import (
    ArtifactImportError, ImportLimitExceeded, ImportLimits, import_artifact,
)
from qeclang.workflow.json_input import canonical_json
from qeclang.workflow.program import ProgramNode


def node(name, op, *inputs, **params):
    return dict(id=name, op="lift." + op, inputs=list(inputs), params=params)


def parse(*nodes):
    return Program.from_dict(dict(schema="qeclang.program.v1", nodes=list(nodes),
                                  outputs=[nodes[-1]["id"]]))


@pytest.fixture(scope="module")
def proofs():
    lift = _candidate([0, 4, 5], [0, 1, 3, 4], 6)
    cert = certify_cyclic_quotient(lift)["certificate"]
    orbit = certify_cyclic_distance(lift, cert)
    return (lift, cert, {
        "logical": synthesize_cyclic_logical(lift, cert, sector="x", coordinates=["0x1", "0x0"]),
        "translated": materialize_cyclic_distance_witness(lift, orbit),
        "distance": orbit, "low_weight": certify_cyclic_low_weight(lift, cert),
    })


def imported(proofs, kind):
    lift, cert, records = proofs
    record = deepcopy(records[kind])
    del record["chart_certificate"]
    op = "logical" if kind == "translated" else kind
    return (node("src", "literal", construction=to_dict(lift)),
            node("chart", "import_cyclic_chart", "src", certificate=cert),
            node("proof", "import_cyclic_" + op, "src", "chart", record=record))


@pytest.mark.parametrize("kind", ["logical", "translated", "distance", "low_weight"])
def test_typed_imports_bind_to_named_lift_and_share_one_chart(proofs, kind, monkeypatch):
    def forbid(*args, **kwargs):
        pytest.fail("parsing attempted polynomial verification")

    monkeypatch.setattr(chart, "_check_sector", forbid)
    lift, entry, evidence = imported(proofs, kind)
    baseline = node("base", "cyclic_chart_distance", "src", "chart")
    join = node("join", "cyclic_intersection", "src", "proof", "base")
    plan = parse(lift, entry, evidence, baseline, join)
    assert plan.nodes[1].result_type == "cyclic_chart" and plan.nodes[1].code_id == "src"
    for claim in plan.nodes[2:]:
        assert (claim.result_type, claim.code_id, claim.sector) == ("cyclic_distance_claim", "src", "pauli")
    twin = {**lift, "id": "twin"}
    with pytest.raises(ValueError, match="bound"):
        parse(lift, twin, entry, {**evidence, "inputs": ["twin", "chart"]})
    with pytest.raises(ValueError, match="bound"):
        parse(lift, twin, entry, evidence, baseline, {**join, "inputs": ["twin", "base", "proof"]})
    with pytest.raises(ValueError):
        parse(lift, entry, {**evidence, "params": {"record": proofs[2][kind]}})
    evidence["params"]["origin"] = {}
    with pytest.raises(ValueError):
        parse(lift, entry, evidence)


@pytest.mark.parametrize("kind,mutate", [
    ("logical", lambda r: r.update(status="zero_class")),
    ("logical", lambda r: r.update(coordinates=["0x0", "0x0"])),
    ("logical", lambda r: r.update(operator=[False], weight=1)),
    ("logical", lambda r: r.update(dual=[1, 1], dual_weight=2)),
    ("translated", lambda r: r.pop("boundary_multiplier")),
    ("translated", lambda r: r.update(boundary_multiplier="0x10")),
    ("low_weight", lambda r: r.update(status="budget_exhausted")),
    ("low_weight", lambda r: r.update(through=True)),
    ("low_weight", lambda r: r["proof"]["witness"].update(sites=[0, 12])),
    ("low_weight", lambda r: r["proof"]["layers"].append([])),
    ("distance", lambda r: r.update(coverage_complete=1)),
    ("distance", lambda r: r["winner"].update(coordinates=["0x4", "0x0"])),
    ("distance", lambda r: r["orbits"][0].update(period=False)),
    ("distance", lambda r: r["orbits"][0]["coset"].update(chart_certificate=None)),
    ("distance", lambda r: r["orbits"][0]["coset"]["usage"].update(transitions=True)),
])
def test_reject_malformed_compact_proof_fields(proofs, kind, mutate):
    lift, entry, evidence = imported(proofs, kind)
    mutate(evidence["params"]["record"])
    with pytest.raises(ValueError):
        parse(lift, entry, evidence)


def test_nominal_direct_component_identity_even_at_unit_multiplicity(proofs):
    parent, cert, _ = proofs
    factor = factor_cyclic_components(parent)["certificate"]
    assert factor["copies"] == 1 and factor["child"] == cert["source"]
    root = node("root", "literal", construction=to_dict(parent))
    child = node("a", "cyclic_component", "root", certificate=factor)
    grandchild = node("b", "cyclic_component", "a", certificate=factor)
    imported_chart = node("chart", "import_cyclic_chart", "b", certificate=cert)
    base = node("base", "cyclic_chart_distance", "b", "chart")
    before = [root, child, grandchild, imported_chart, base]
    first = node("to_a", "cyclic_transport", "a", "b", "base")
    last = node("to_root", "cyclic_transport", "root", "a", "to_a")
    assert parse(*before, first, last).nodes[-1].code_id == "root"
    for bad in (("root", "b", "base"), ("root", "a", "base"), ("root", "root", "base")):
        with pytest.raises(ValueError, match="direct component"):
            parse(*before, node("bad", "cyclic_transport", *bad))


def test_shared_inputs_do_not_reparse_lift_or_chart_literals(proofs, monkeypatch):
    lift, entry, evidence = imported(proofs, "low_weight")

    def forbid(node):
        pytest.fail("static validation decoded an earlier node's parameter payload")

    monkeypatch.setattr(ProgramNode, "params", property(forbid))
    copies = [{**evidence, "id": f"copy_{i}"} for i in range(20)]
    assert len(parse(lift, entry, *copies).nodes) == 22


def test_binomial_bridge_requires_one_factor_and_the_same_source():
    folder = Path(__file__).resolve().parents[2] / "examples" / "constructions"
    for name in ("binomial_13", "binomial_rectangle"):
        lift = load(folder / (name + ".json"))
        literal = node("src", "literal", construction=to_dict(lift))
        proof = node("bin", "import_binomial_distance", "src",
                     certificate=certify_binomial_distance(lift)["certificate"])
        convert = node("claim", "cyclic_from_binomial", "src", "bin")
        assert parse(literal, proof).nodes[-1].result_type == "structural_distance"
        if name == "binomial_13":
            assert parse(literal, proof, convert).nodes[-1].code_id == "src"
            with pytest.raises(ValueError, match="bound"):
                parse(literal, {**literal, "id": "copy"}, proof, {**convert, "inputs": ["copy", "bin"]})
        else:
            with pytest.raises(ValueError, match="one cyclic factor"):
                parse(literal, proof, convert)


def test_equal_axis_ratios_do_not_make_a_matrix_seed_scalar(proofs):
    lift, entry, _ = imported(proofs, "distance")
    data = lift["params"]["construction"]
    data["orders"] = [3]
    data["a"] = dict(shape=[2, 2], entries=[[[], []], [[], []]])
    data["b"] = dict(shape=[1, 1], entries=[[[]]])
    assert parse(lift).nodes[0].n == 12
    with pytest.raises(ValueError, match="scalar seeds"):
        parse(lift, entry)


def _claim(cert):
    return dict(schema=CLAIM_SCHEMA, source=cert["source"], **cert["claim"], status="bounded",
                lower_bound=1, upper_bound=3, distance=None)


def test_symbolic_artifact_limits_and_detached_values(proofs):
    _, cert, _ = proofs
    limits = ImportLimits(max_axis=0, max_matrix_bits=0, max_lift_sites=12, max_lift_group_size=6)
    for kind, payload in (("cyclic_chart", cert), ("cyclic_distance_claim", _claim(cert))):
        artifact = describe(kind, payload)
        saved = import_artifact(artifact, kind, limits=limits)
        assert saved == payload and saved is not payload and saved is not artifact["payload"]
        for extra in (dict(max_lift_sites=11), dict(max_lift_group_size=5), dict(max_lift_factors=0)):
            with pytest.raises(ImportLimitExceeded):
                import_artifact(artifact, kind, limits=replace(limits, **extra))


def test_rehashed_artifacts_must_obey_internal_shape_rules(proofs):
    _, cert, _ = proofs
    malformed = []
    for change in (dict(distance=1), dict(status="exact"), dict(rank_z=3), dict(k=False),
                   dict(extra=None), dict(upper_bound=13), dict(lower_bound=True), dict(n=13)):
        malformed.append(("cyclic_distance_claim", {**_claim(cert), **change}))
    for change in (dict(s="0x40"), dict(g="0x80"), dict(t="0x00"), dict(delta=True), dict(extra=None)):
        chart_copy = deepcopy(cert)
        chart_copy["sectors"]["z"].update(change)
        malformed.append(("cyclic_chart", chart_copy))
    for kind, payload in malformed:
        with pytest.raises(ValueError):
            describe(kind, payload)
        wire = dict(kind=kind, payload=payload)
        digest = sha256(canonical_json(dict(schema=ARTIFACT_SCHEMA, **wire)).encode()).hexdigest()
        with pytest.raises(ArtifactImportError):
            import_artifact({**wire, "digest": digest}, kind)
