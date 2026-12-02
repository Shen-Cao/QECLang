from copy import deepcopy
from dataclasses import replace

import pytest

from qeclang.algebra import BinaryMatrix
from qeclang.analysis import binomial_distance, binomial_lattice
from qeclang.archive import ArchiveLimits, ArchiveRefused, InMemoryEvidenceStore, publish, retrieve
from qeclang.constructions import LiftedProduct
from qeclang.constructions.records import fingerprint, to_dict
from qeclang.symbolic import GroupAlgebraElement, GroupAlgebraMatrix
from qeclang.workflow import ExecutionLimits, InspectionLimits, Program, ProgramLimits, execute, inspect_run, replay
from qeclang.workflow.artifacts import describe
from qeclang.workflow.import_artifact import ImportLimitExceeded, ImportLimits, import_artifact
from qeclang.workflow.json_input import JSONLimitExceeded


def source(second=5, *, order=13, a_support=(0, 1)):
    def matrix(support):
        word = GroupAlgebraElement.from_terms((order,), ((i,) for i in support))
        return GroupAlgebraMatrix(((word,),), 1, (order,))
    return LiftedProduct(matrix(a_support), matrix((0, second)))


def program(lift, certificate, *, repeat=False, limits=ProgramLimits()):
    nodes = [dict(id="source", op="lift.literal", inputs=[], params={"construction": to_dict(lift)}),
             dict(id="exact", op="lift.import_binomial_distance", inputs=["source"],
                  params={"certificate": certificate})]
    if repeat:
        nodes.append({**nodes[-1], "id": "again"})
    return Program.from_dict(dict(schema="qeclang.program.v1", nodes=nodes,
                                  outputs=[node["id"] for node in nodes[1:]]), limits=limits)


@pytest.fixture
def lift_and_cert():
    lift = source()
    c = binomial_distance.certify_binomial_distance(lift)["certificate"]
    assert c["claim"]["distance"] == 5
    return lift, c


def test_structural_claim_replay_and_archive_with_no_physical_or_lattice_production(lift_and_cert, monkeypatch):
    lift, c = lift_and_cert
    p = program(lift, c)
    assert (p.nodes[-1].result_type, p.nodes[-1].code_id, p.nodes[-1].sector) == (
        "structural_distance", "source", "pauli")

    def trap(*args, **kwargs):
        pytest.fail("certified import invoked a producer, rank solver or physical lowering")

    monkeypatch.setattr(binomial_distance, "certify_binomial_distance", trap)
    monkeypatch.setattr(binomial_lattice, "reduced_kernel_basis", trap)
    for method in ("lower", "sparse_checks", "symbolic_checks"):
        monkeypatch.setattr(LiftedProduct, method, trap)
    for method in ("rank", "solve", "rref"):
        monkeypatch.setattr(BinaryMatrix, method, trap)
    execution = ExecutionLimits(max_axis=0, max_matrix_bits=0, max_rank_steps=0, max_candidates=0)
    inspector = InspectionLimits(max_rank_steps=0, artifacts=ImportLimits(max_axis=0, max_matrix_bits=0))
    run = execute(p, limits=execution, verify_relations=False)
    assert run["status"] == "completed" and replay(p, run, limits=execution, verify_relations=False)
    artifact = run["artifacts"][run["outputs"]["exact"]]
    assert artifact == describe("structural_distance", c)
    assert import_artifact(artifact, "structural_distance", limits=inspector.artifacts) == c
    review = inspect_run(p, run, limits=inspector)
    claim, = review["claims"]
    assert review["status"] == "checked" and claim["source"] == fingerprint(lift)
    assert claim["predicate"] == "structural_css_distance" and claim["value"] == 5
    assert all(claim[key] == value for key, value in c["claim"].items())
    assert claim["evidence"] == artifact["digest"]
    assert claim["verification_steps"] == review["reader_usage"]["lift_comparison_units"] > 0
    assert review["reader_usage"]["certificates"] == 1
    store, limits = InMemoryEvidenceStore(), ArchiveLimits(inspection=inspector)
    receipt = publish(p, run, store, limits=limits)
    reread = retrieve(store, receipt["bundle_id"], limits=limits, expected_program=p.fingerprint())
    assert reread["inspection"]["claims"] == [claim]
    with pytest.raises(ArchiveRefused):
        retrieve(store, receipt["bundle_id"], limits=replace(limits, inspection=replace(inspector, max_certificates=0)))


@pytest.mark.parametrize("forge", ["source", "distance", "sector", "rank", "determinant"])
def test_consistently_rehashed_false_claim_fails_execution_and_fresh_inspection(lift_and_cert, forge):
    lift, c = lift_and_cert
    p = program(lift, c)
    run = execute(p)
    wrong = deepcopy(c)
    if forge == "source":
        wrong["source"] = fingerprint(source(4))
    elif forge == "determinant":
        wrong["basis"][1] = wrong["basis"][0].copy()
    elif forge == "rank":
        wrong["claim"].update(rank_x=0, rank_z=0, k=lift.n)
    elif forge == "sector":
        wrong["claim"]["d_x"] += 1
    else:
        wrong["claim"].update(distance=4, d_x=4, d_z=4)
    forged_program = program(lift, wrong)
    failed = execute(forged_program, verify_relations=False)
    assert failed["status"] == "verification_failed" and "exact" not in failed["outputs"]
    old = run["outputs"]["exact"]
    altered = describe("structural_distance", wrong)
    # A well-formed, freshly hashed artifact can be decoded in isolation.
    assert import_artifact(altered, "structural_distance") == wrong
    del run["artifacts"][old]
    run["artifacts"][altered["digest"]] = altered
    run["trace"][1]["output"] = run["outputs"]["exact"] = altered["digest"]
    run["program"] = forged_program.fingerprint()
    for supplied in (forged_program, p):
        run["program"] = supplied.fingerprint()
        report = inspect_run(supplied, run)
        assert report["status"] == "invalid_record" and not report["claims"]


def test_aggregate_refusal_preserves_only_the_first_completed_claim(lift_and_cert):
    lift, c = lift_and_cert
    once = execute(program(lift, c))
    units = once["ledger"]["used"]["lift_comparison_units"]
    p = program(lift, c, repeat=True)
    run = execute(p, limits=ExecutionLimits(max_lift_comparison_units=units+1))
    assert run["status"] == "budget_exhausted"
    assert run["trace"][-1]["resource"] == "binomial_verification"
    assert run["ledger"]["used"]["lift_comparison_units"] == units+1
    prefix = inspect_run(p, run, allow_prefix=True)
    assert prefix["status"] == "checked_prefix" and [c["node"] for c in prefix["claims"]] == ["exact"]
    full = execute(p, limits=ExecutionLimits(max_lift_comparison_units=2**100))
    assert full["status"] == "completed" and len(full["artifacts"]) == 2
    for policy in (InspectionLimits(max_certificates=1), InspectionLimits(max_lift_comparison_units=units+1)):
        report = inspect_run(p, full, limits=policy)
        assert report["status"] == "budget_exhausted" and report["claims"] == []


def test_bounded_fixed_arity_and_separate_symbolic_site_limits(lift_and_cert):
    lift, c = lift_and_cert
    with pytest.raises(ValueError):
        program(lift, dict(c, basis=[[1, 2, 3], [0, 1]]))
    with pytest.raises(ValueError):
        program(lift, dict(c, claim={**c["claim"], "k": True}))
    with pytest.raises(JSONLimitExceeded):
        program(lift, dict(c, basis=[[1 << 65, 0], [0, 1]]))
    with pytest.raises(ValueError, match="blocklength"):
        program(lift, dict(c, claim={**c["claim"], "n": lift.n+1}))
    a = describe("structural_distance", c)
    with pytest.raises(ImportLimitExceeded):
        import_artifact(a, "structural_distance", limits=ImportLimits(max_lift_sites=lift.n-1))
    with pytest.raises(ImportLimitExceeded):
        import_artifact(a, "structural_distance", limits=ImportLimits(max_integer_bits=3))
    result = execute(program(source(a_support=(0,)), c))
    assert result["status"] == "verification_failed" and not result["outputs"]
