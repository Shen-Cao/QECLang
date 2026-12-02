from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import FrozenInstanceError, replace

import pytest

from qeclang.analysis.binomial_distance import certify_binomial_distance, check_binomial_distance
from qeclang.analysis.binomial_residual import (FACTS_SCHEMA, PAULI_SCHEMA, BinomialResidualLimits,
                                               classify_binomial_residual, prepare_binomial_residual)
from qeclang.analysis.binomial_residual import producer
from qeclang.analysis.binomial_residual.check import check_binomial_residual
from qeclang.constructions import LiftedProduct
from qeclang.symbolic import GroupAlgebraElement, GroupAlgebraMatrix


def source(orders=(2,2,2), p=(1,0,0), q=(0,1,0)):
    def matrix(step):
        value = GroupAlgebraElement.from_terms(orders, ((0,)*len(orders),step))
        return GroupAlgebraMatrix(((value,),),1,orders)
    return LiftedProduct(matrix(p),matrix(q))


def pauli(x=(),z=()):
    return {"schema": PAULI_SCHEMA,"x":list(x),"z":list(z)}


FACTS = ("basis", "classification", "weight", "syndrome", "logical_components")


def forbidden(*a, **k):
    raise AssertionError("prepared shot reached source admission or preparation")


def test_prepared_outputs_agree_with_one_shot_and_can_supply_detached_evidence():
    lift = source()
    proof = certify_binomial_distance(lift)["certificate"]
    prep = prepare_binomial_residual(lift, proof)
    assert prep.status == "prepared" and prep.reason is None and prep.usage["steps"] == prep.context.preparation_steps
    context = prep.context
    assert context.n == 16 and context.basis == ((2,0),(0,2))
    for error, correction in ((pauli(),None), (pauli([0],[0]),None),
                              (pauli(z=[0,1,4,5]),None), (pauli([3],[3]),pauli([3],[3]))):
        facts = context.classify(error, correction=correction)
        row = classify_binomial_residual(lift, proof, error, correction=correction)
        assert row["status"] == facts["status"] == "checked" and facts["schema"] == FACTS_SCHEMA
        assert not {"distance_certificate","error","correction"} & set(facts)
        assert row["source"] == facts["source"] == prep.source == context.source
        assert all(facts[k] == row[k] for k in FACTS)
        for key in row["usage"]:
            assert row["usage"][key] == context.preparation_usage[key]+facts["usage"][key]
        detached = {**row, **{k:facts[k] for k in FACTS}, "usage":facts["usage"],
                    "distance_certificate":context.distance_certificate}
        assert check_binomial_residual(lift, detached)["status"] == "checked"


def test_verified_certificate_snapshot_and_output_mutation_isolation(monkeypatch):
    lift = source()
    incoming = certify_binomial_distance(lift)["certificate"]
    expected = deepcopy(incoming)
    original = producer._distance_review
    def verify_private(source, proof, work):
        incoming["claim"]["k"] += 1
        incoming["basis"].clear()
        assert proof == expected
        return original(source, proof, work)
    monkeypatch.setattr(producer, "_distance_review", verify_private)
    prep = prepare_binomial_residual(lift, incoming)
    ctx = prep.context
    assert ctx.distance_certificate == expected
    first = ctx.distance_certificate
    first.clear()
    assert ctx.distance_certificate == expected
    noise = pauli(z=[0,1,4,5])
    result = ctx.classify(noise)
    original_result = deepcopy(result)
    result["basis"].clear()
    result["syndrome"]["x_checks"].append(22)
    result["logical_components"][0]["z"].clear()
    result["usage"].clear()
    result["limits"].clear()
    prep.usage.clear()
    ctx.preparation_usage.clear()
    assert ctx.classify(noise) == original_result and prep.usage["steps"] > 0
    with pytest.raises(FrozenInstanceError):
        ctx.n = 0
    with pytest.raises(FrozenInstanceError):
        ctx._geometry.orders = ()
    with pytest.raises(TypeError):
        ctx._geometry.edges["z",0] = None
    with pytest.raises(FrozenInstanceError):
        ctx._section.stages[0].order = 0
    with pytest.raises(FrozenInstanceError):
        ctx.limits.max_steps = 0
    with pytest.raises(ValueError, match="InitVar"):
        replace(ctx, n=0)


def test_concurrent_calls_have_no_intershot_cache_or_repeated_admission(monkeypatch):
    lift = source()
    ctx = prepare_binomial_residual(lift, certify_binomial_distance(lift)["certificate"]).context
    words = [pauli([0],[0]),pauli(),pauli(z=[0,1,4,5]),pauli(x=[5,7])]
    expected = [ctx.classify(word) for word in words]
    import qeclang.analysis.binomial_distance as distance
    import qeclang.analysis.binomial_residual.prepared as prepared
    monkeypatch.setattr(distance, "fingerprint", forbidden)
    monkeypatch.setattr(producer, "check_binomial_distance", forbidden)
    monkeypatch.setattr(producer, "_prepare_geometry", forbidden)
    monkeypatch.setattr(producer, "prepare_section", forbidden)
    monkeypatch.setattr(prepared, "canonical_json", forbidden)
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(ctx.classify, words*25))
    assert results == expected*25
    assert all(row["usage"]["steps"] == 0 for row in results)
    assert expected[2]["usage"]["located_vertices"] > 0


def test_shot_source_and_input_limits_and_partial_coordinate_spend():
    lift = source()
    proof = certify_binomial_distance(lift)["certificate"]
    limits = BinomialResidualLimits(max_input_sites=5)
    ctx = prepare_binomial_residual(lift, proof, limits=limits).context
    error = pauli(z=[0,1,4,5])
    good = ctx.classify(error, limits=replace(limits, max_steps=0))
    assert good["status"] == "checked" and good["usage"]["steps"] == 0
    for policy in (replace(limits,max_input_sites=3),replace(limits,max_integer_bits=4),
                   replace(limits,max_factors=2),replace(limits,max_coordinate_steps=good["usage"]["coordinate_steps"]-1)):
        refusal = ctx.classify(error, limits=policy)
        assert refusal["status"] == "budget_exhausted" and all(refusal[k] is None for k in FACTS)
    assert refusal["usage"]["coordinate_steps"] > 0
    assert ctx.classify(pauli(z=[2,2]))["status"] == "invalid_record"
    assert ctx.classify(pauli(z=[0]*6))["usage"]["input_sites"] == 0


def test_preparation_refusal_boundaries_and_one_shot_order(monkeypatch):
    lift = source()
    cert = certify_binomial_distance(lift)["certificate"]
    complete = prepare_binomial_residual(lift, cert)
    exact = complete.usage["steps"]
    limits = BinomialResidualLimits()
    assert prepare_binomial_residual(lift, cert, limits=replace(limits,max_steps=exact)).status == "prepared"
    for bound in (0,exact-1):
        result = prepare_binomial_residual(lift, cert, limits=replace(limits,max_steps=bound))
        assert result.status == "budget_exhausted" and result.context is None and result.usage["steps"] == bound
    invalid = deepcopy(cert)
    invalid["claim"]["distance"] += 1
    assert prepare_binomial_residual(lift, invalid).status == "invalid_record"
    assert prepare_binomial_residual(lift, {"basis":[1]*400}).status == "invalid_record"
    unsupported = source(p=(0,0,0))
    assert prepare_binomial_residual(unsupported, {}).status == "unsupported"
    checked_steps = check_binomial_distance(lift,cert)["steps"]
    monkeypatch.setattr(producer, "_prepare_geometry", forbidden)
    invalid_word = classify_binomial_residual(lift,cert,pauli([17]))
    assert invalid_word["status"] == "invalid_record" and invalid_word["usage"]["steps"] == checked_steps
    monkeypatch.setattr(producer, "_distance_review", forbidden)
    layout_refusal = classify_binomial_residual(lift,cert,pauli([0]*3),limits=replace(limits,max_input_sites=2))
    assert layout_refusal["status"] == "budget_exhausted" and layout_refusal["usage"]["steps"] == 0
