"""Membership, finite-domain ceilings and independent member distance joins."""
from copy import deepcopy
from dataclasses import replace

import pytest

from qeclang.analysis import syndrome_branch
from qeclang.analysis.cyclic_quotient import chart
from qeclang.analysis.divisor_bound import producer as ceilings
from qeclang.constructions import LiftedProduct
from qeclang.constructions.cyclic_domain import (
    CyclicDivisorDomain, CyclicDivisorSpec, build_cyclic_domain, certify_cyclic_choice,
)
from qeclang.experiments.cyclic_portfolio import CyclicPortfolioLimits, producer as portfolios
from qeclang.experiments.domain_optimum.model import OptimumReaderLimits
from qeclang.experiments.domain_optimum.proof import certify_domain_optimum, check_domain_optimum
from qeclang.workflow.artifacts import describe
from qeclang.workflow.json_input import measure_json_data


LIMITS = OptimumReaderLimits()


def _inputs(spec, index=0, *, target=None, portfolio=CyclicPortfolioLimits()):
    domain = build_cyclic_domain(spec)
    return (spec, certify_cyclic_choice(domain, index), ceilings.certify_divisor_bound(spec, target=target),
            portfolios.certify_cyclic_portfolio(domain.select(index), limits=portfolio))


def _refusal(row, status="invalid_record"):
    assert row["status"] == status and row["reason"]
    assert all(row.get(k) is None for k in (
        "size", "index", "n", "k", "source", "lower_bound", "upper_bound", "maximum",
        "member_lower", "member_upper", "member_distance", "choice", "bound", "portfolio",
    ))


def test_a3_optimum_needs_no_new_search_or_index(monkeypatch):
    spec, choice, bound, portfolio = _inputs(CyclicDivisorSpec(24, 9, 4, 4), 29973)

    def forbid(*args, **kwargs):
        pytest.fail("proof composition invoked a producer or expanded the selected lift")

    for module, fn in ((ceilings, "certify_divisor_bound"), (portfolios, "certify_cyclic_portfolio"),
                       (chart, "_produce_sector"), (CyclicDivisorDomain, "select"),
                       (syndrome_branch, "certify_syndrome_branch"), (LiftedProduct, "lower")):
        monkeypatch.setattr(module, fn, forbid)
    proof = certify_domain_optimum(spec, choice, bound, portfolio)
    assert proof["status"] == "optimal" and proof["maximum"] == proof["member_distance"] == 8
    assert (proof["n"], proof["k"], proof["size"], proof["index"]) == (48, 6, 182329, 29973)
    assert proof["source"] == choice["source"] == portfolio["source"]
    choice["chart_certificate"].clear()
    bound["spec"].clear()
    portfolio["run"].clear()
    result = check_domain_optimum(spec, proof)
    assert result["status"] == "checked" and result["result_status"] == "optimal"
    assert result["reader_usage"]["workflow"]["exclusion_verify_steps"] > 0
    assert result["reader_usage"] == proof["reader_usage"]


def test_domain_ceiling_closes_an_open_member_interval():
    policy = CyclicPortfolioLimits(max_probes=0, max_orbit_work=0)
    policy = replace(policy, execution=replace(policy.execution, max_axis=0, max_exclusion_indices=0))
    args = _inputs(CyclicDivisorSpec(8, 0x11, 2, 4), portfolio=policy)
    assert (args[3]["lower_bound"], args[3]["upper_bound"]) == (2, 3)
    proof = certify_domain_optimum(*args)
    checked = check_domain_optimum(args[0], proof)
    assert checked["result_status"] == "optimal" and checked["maximum"] == 2
    assert checked["member_lower"] == checked["member_upper"] == checked["member_distance"] == 2


def test_member_upper_is_not_a_domain_ceiling():
    spec = CyclicDivisorSpec(5, 3, 2, 2)
    proof = certify_domain_optimum(*_inputs(spec))
    assert proof["status"] == "bounded" and proof["maximum"] is None
    assert proof["member_lower"] == proof["member_upper"] == proof["member_distance"] == 2
    assert (proof["lower_bound"], proof["upper_bound"]) == (2, 5)
    assert check_domain_optimum(spec, proof)["result_status"] == "bounded"
    # Another member of the very same finite domain actually exceeds two.
    other = certify_domain_optimum(*_inputs(spec, 2))
    assert other["member_distance"] == 3
    forged = dict(proof, status="optimal", reason=None, maximum=2, upper_bound=2)
    _refusal(check_domain_optimum(spec, forged))


def test_reject_foreign_sources_domains_and_stale_target_verdicts():
    spec, choice, bound, portfolio = _inputs(CyclicDivisorSpec(4, 3, 2, 2), target=4)
    _, alternate, _, different = _inputs(spec, 2)
    assert choice["source"] != alternate["source"] and choice["k"] == alternate["k"]
    for args in ((choice, bound, different), (alternate, bound, portfolio),
                 (choice, dict(bound, target=5), portfolio), (choice, dict(bound, target=True), portfolio)):
        _refusal(certify_domain_optimum(spec, *args))
    proof = certify_domain_optimum(spec, choice, bound, portfolio)
    _refusal(check_domain_optimum(replace(spec, anchored=False), proof))
    _refusal(check_domain_optimum(spec, dict(proof, bound=dict(bound, target=5))))


def test_zero_dimension_and_unavailable_bound_do_not_prove_a_maximum():
    for spec in (CyclicDivisorSpec(3, 1, 1, 0), CyclicDivisorSpec(3, 1, 3, 3)):
        result = certify_domain_optimum(*_inputs(spec))
        _refusal(result)
        _refusal(check_domain_optimum(spec, result), "no_evidence")
        _refusal(check_domain_optimum(spec, dict(result, maximum=1)))


@pytest.mark.parametrize("key", [
    "lower_bound", "upper_bound", "member_lower", "member_upper", "maximum", "member_distance", "size", "index",
])
def test_integer_claims_reject_boolean_aliases(key):
    spec = CyclicDivisorSpec(3, 1, 0, 0)
    proof = certify_domain_optimum(*_inputs(spec))
    assert proof["maximum"] == 1
    _refusal(check_domain_optimum(spec, {**proof, key: bool(proof[key])}))


def test_rehashed_false_member_interval_cannot_claim_the_domain_maximum():
    spec = CyclicDivisorSpec(4, 3, 2, 2)
    proof = certify_domain_optimum(*_inputs(spec))
    member = proof["portfolio"]
    run = member["run"]
    selected = member["claim_node"]
    payload = run["artifacts"].pop(run["outputs"][selected])["payload"]
    false = describe("cyclic_distance_claim", dict(payload, lower_bound=4, upper_bound=4, distance=4))
    run["artifacts"][false["digest"]] = false
    run["trace"][-1]["output"] = run["outputs"][selected] = false["digest"]
    member.update(lower_bound=4, upper_bound=4, distance=4)
    proof.update(status="optimal", reason=None, lower_bound=4, member_lower=4, member_upper=4,
                 member_distance=4, maximum=4)
    _refusal(check_domain_optimum(spec, proof))


def test_independent_caps_and_malformed_usage_cannot_release_partial_claims():
    args = _inputs(CyclicDivisorSpec(4, 3, 2, 2))
    proof = certify_domain_optimum(*args)
    cost = proof["reader_usage"]
    size = measure_json_data(proof, limits=LIMITS.wire)
    exact = replace(LIMITS, wire=replace(LIMITS.wire, max_bytes=size),
                    domain=replace(LIMITS.domain, max_steps=cost["choice_steps"], max_chart_steps=cost["chart_steps"]),
                    bound=replace(LIMITS.bound, max_steps=cost["bound_steps"]))
    assert certify_domain_optimum(*args, limits=exact) == proof
    assert check_domain_optimum(args[0], proof, limits=exact)["status"] == "checked"
    for caps in (dict(wire=replace(exact.wire, max_bytes=size-1)),
                 dict(domain=replace(exact.domain, max_steps=cost["choice_steps"]-1)),
                 dict(domain=replace(exact.domain, max_chart_steps=cost["chart_steps"]-1)),
                 dict(domain=replace(exact.domain, max_half_tuples=0)),
                 dict(bound=replace(exact.bound, max_steps=cost["bound_steps"]-1)),
                 dict(program=replace(exact.program, max_nodes=1)),
                 dict(inspection=replace(exact.inspection, max_lift_comparison_units=0))):
        limits = replace(exact, **caps)
        refused = certify_domain_optimum(*args, limits=limits)
        _refusal(refused, "budget_exhausted")
        _refusal(check_domain_optimum(args[0], refused), "no_evidence")
        _refusal(check_domain_optimum(args[0], proof, limits=limits), "budget_exhausted")
    bad = deepcopy(proof)
    bad["reader_usage"]["workflow"]["rank_steps"] = False
    _refusal(check_domain_optimum(args[0], bad))
