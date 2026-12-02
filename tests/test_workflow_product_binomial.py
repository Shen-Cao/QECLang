from copy import deepcopy
from dataclasses import replace
from math import prod

import pytest

from qeclang.analysis import binomial_distance as arithmetic, binomial_lattice
from qeclang.archive import ArchiveLimits, ArchiveRefused, InMemoryEvidenceStore, publish, retrieve
from qeclang.constructions import LiftedProduct
from qeclang.constructions.records import fingerprint, to_dict
from qeclang.symbolic import GroupAlgebraElement, GroupAlgebraMatrix
from qeclang.workflow import ExecutionLimits, InspectionLimits, Program, ProgramLimits, execute, inspect_run, replay
from qeclang.workflow.artifacts import describe
from qeclang.workflow.import_artifact import ImportLimits, import_artifact


def two_binomials(orders, p, q):
    def seed(displacement):
        word = GroupAlgebraElement.from_terms(orders, ((0,)*len(orders), displacement))
        return GroupAlgebraMatrix(((word,),), 1, orders)
    return LiftedProduct(seed(p), seed(q))


def as_program(lift, certificate, policy=ProgramLimits()):
    return Program.from_dict({"schema": "qeclang.program.v1", "outputs": ["exact"], "nodes": [
        dict(id="source", op="lift.literal", inputs=[], params={"construction": to_dict(lift)}),
        dict(id="exact", op="lift.import_binomial_distance", inputs=["source"],
             params={"certificate": certificate})]}, limits=policy)


def test_componentwise_congruence_differs_from_flattened_site_arithmetic_and_archives(monkeypatch):
    # Group Z2 x Z3 with steps (0,1),(1,2). Replacing the two coordinates by
    # flat labels 1,5 in Z6 would give distance 2 instead of 3.
    lift = two_binomials((2, 3), (0, 1), (1, 2))
    cert = arithmetic.certify_binomial_distance(lift)["certificate"]
    flat = two_binomials((6,), (1,), (5,))
    assert arithmetic.certify_binomial_distance(flat)["distance"] == 2
    assert cert["schema"] == arithmetic.PRODUCT_SCHEMA and cert["claim"]["distance"] == 3
    p = as_program(lift, cert)

    def trap(*args, **kwargs):
        pytest.fail("verifier called an expansion or period-basis producer")

    for name in ("lower", "symbolic_checks", "sparse_checks"):
        monkeypatch.setattr(LiftedProduct, name, trap)
    for name in ("reduced_product_basis", "reduced_kernel_basis", "_gauss_reduce"):
        monkeypatch.setattr(binomial_lattice, name, trap)
    run_limits = ExecutionLimits(max_axis=0, max_matrix_bits=0, max_blocks=0, max_candidates=0)
    reader = InspectionLimits(artifacts=ImportLimits(max_axis=0, max_matrix_bits=0))
    run = execute(p, limits=run_limits)
    assert run["status"] == "completed" and replay(p, run, limits=run_limits)
    assert run["trace"][1]["evidence"]["verifier"] == arithmetic.PRODUCT_SCHEMA
    review = inspect_run(p, run, limits=reader)
    claim, = review["claims"]
    assert review["status"] == "checked" and claim["value"] == claim["d_x"] == claim["d_z"] == 3
    artifact = run["artifacts"][run["outputs"]["exact"]]
    assert import_artifact(artifact, "structural_distance", limits=reader.artifacts) == cert
    store = InMemoryEvidenceStore()
    receipt = publish(p, run, store, limits=ArchiveLimits(inspection=reader))
    recovered = retrieve(store, receipt["bundle_id"], expected_program=p.fingerprint())
    assert recovered["inspection"]["claims"] == [claim]
    narrow = ArchiveLimits(inspection=replace(reader, artifacts=replace(reader.artifacts, max_lift_group_size=5)))
    with pytest.raises(ArchiveRefused) as error:
        retrieve(store, receipt["bundle_id"], limits=narrow)
    assert error.value.inspection["status"] == "budget_exhausted"


def test_late_factor_membership_still_checked_after_index_gcd_reaches_one():
    lift = two_binomials((2, 3), (1, 0), (0, 1))
    cert = arithmetic.certify_binomial_distance(lift)["certificate"]
    assert cert["claim"]["k"] == 2
    valid = as_program(lift, cert)
    run = execute(valid)
    # Same kernel index 6 and a reduced basis. Both vectors meet the mod-2
    # equation, but (0,1) breaks the mod-3 equation. Claim its four-norm minimum.
    wrong = dict(cert, basis=[[0, 1], [6, 0]], claim={**cert["claim"], "distance": 1, "d_x": 1, "d_z": 1})
    forged = as_program(lift, wrong)
    failed = execute(forged)
    assert failed["status"] == "verification_failed" and not failed["outputs"]
    key = run["outputs"]["exact"]
    del run["artifacts"][key]
    artifact = describe("structural_distance", wrong)
    key = artifact["digest"]
    run["artifacts"][key] = artifact
    run["program"] = forged.fingerprint()
    run["trace"][1]["output"] = run["outputs"]["exact"] = key
    _require_invalid_inspection(forged, run)


def _require_invalid_inspection(program, run):
    reviewed = inspect_run(program, run)
    assert reviewed["status"] == "invalid_record" and not reviewed["claims"]


def test_distinct_source_and_schema_forgery_even_when_claims_and_volumes_match():
    # Redundant unit factors preserve mathematics but remain part of the source identity.
    scalar = two_binomials((5,), (1,), (2,))
    direct = two_binomials((5, 1), (1, 0), (2, 0))
    changed = two_binomials((1, 5), (0, 1), (0, 2))
    cc, dc, other = (arithmetic.certify_binomial_distance(s)["certificate"] for s in (scalar, direct, changed))
    assert dc["claim"] == cc["claim"] == other["claim"]
    for target, certificate in ((scalar, dc), (direct, cc), (direct, other),
                                (scalar, dict(dc, source=fingerprint(scalar))),
                                (direct, dict(cc, source=fingerprint(direct)))):
        p = as_program(target, certificate)
        report = execute(p)
        assert report["status"] == "verification_failed" and not report["outputs"]
        # Correct digests with a matching input program cannot rescue the claim.
        proper = cc if target is scalar else dc
        valid_run = execute(as_program(target, proper))
        altered = deepcopy(valid_run)
        del altered["artifacts"][altered["outputs"]["exact"]]
        artifact = describe("structural_distance", certificate)
        key = artifact["digest"]
        altered["artifacts"][key] = artifact
        altered["program"] = p.fingerprint()
        altered["outputs"]["exact"] = altered["trace"][1]["output"] = key
        _require_invalid_inspection(p, altered)


def test_exact_factor_volume_site_order_and_reader_arithmetic_caps():
    orders = (1,)*15 + (2, 11)
    lift = two_binomials(orders, (0,)*15+(1, 0), (0,)*15+(0, 1))
    arithmetic_limits = arithmetic.BinomialLimits(max_factors=17)
    cert = arithmetic.certify_binomial_distance(lift, limits=arithmetic_limits)["certificate"]
    volume = prod(orders)
    program_policy = ProgramLimits(max_group_factors=17, max_group_size=volume, max_cyclic_order=11,
                                  max_symbolic_sites=2*volume)
    for key, cap in (("max_group_factors", 16), ("max_group_size", volume-1), ("max_cyclic_order", 10),
                     ("max_symbolic_sites", 2*volume-1)):
        with pytest.raises(ValueError):
            as_program(lift, cert, replace(program_policy, **{key: cap}))
    p = as_program(lift, cert, program_policy)
    run = execute(p)
    cost = run["ledger"]["used"]["lift_comparison_units"]
    assert run["status"] == "completed" and cost > 0
    artifacts = ImportLimits(max_lift_factors=17, max_lift_group_size=volume, max_lift_sites=2*volume)
    reader = InspectionLimits(artifacts=artifacts, max_lift_comparison_units=cost)
    assert inspect_run(p, run, limits=reader)["claims"][0]["value"] == 2
    for key, cap in (("max_lift_factors", 16), ("max_lift_group_size", volume-1), ("max_lift_sites", 2*volume-1)):
        refused = inspect_run(p, run, limits=replace(reader, artifacts=replace(artifacts, **{key: cap})))
        assert refused["status"] == "budget_exhausted" and not refused["claims"]
    refused = inspect_run(p, run, limits=replace(reader, max_lift_comparison_units=cost-1))
    assert refused["status"] == "budget_exhausted" and not refused["claims"]
