"""Verify an indexed member proof or population proof under the remaining ledger."""
from dataclasses import replace

from qeclang.analysis.cyclic_quotient.physical import require
from qeclang.workflow.json_input import JSONLimitExceeded
from ..domain_coverage import check_domain_coverage
from ..domain_coverage.model import SCHEMA as COVERAGE
from ..domain_optimum import OptimumReaderLimits, check_domain_optimum
from ..domain_optimum.proof import SCHEMA as OPTIMUM
from ..refinement_evidence import remaining_inspection


def _remaining(policy, used):
    cover = policy.cover
    domain = replace(cover.domain, max_steps=cover.domain.max_steps - used["index_steps"],
                     max_chart_steps=cover.domain.max_chart_steps - used["chart_steps"])
    affine = replace(cover.affine, max_steps=cover.affine.max_steps - used["affine_steps"])
    remaining = replace(cover, domain=domain, affine=affine,
                        max_members=cover.max_members - used["members"],
                        max_groups=cover.max_groups - used["groups"],
                        max_rank_steps=cover.max_rank_steps - used["rank_steps"])
    return replace(policy, cover=remaining,
                   max_evaluations=policy.max_evaluations - used["evaluations"],
                   bound=replace(policy.bound, max_steps=policy.bound.max_steps - used["bound_steps"]),
                   inspection=remaining_inspection(policy.inspection, used))


def _verified(review, used):
    cost = review["reader_usage"]
    for key, amount in cost["workflow"].items():
        used["workflow"][key] = used["workflow"].get(key, 0) + amount
    used["bound_steps"] += cost["bound_steps"]
    if review["status"] == "budget_exhausted":
        raise JSONLimitExceeded(review["reason"])
    require(review["status"] == "checked", review["reason"] or "invalid distance evidence")


def verify_domain(domain, evidence, limits, used):
    """Return member and common bounds plus the witness inside this exact domain."""
    cap = _remaining(limits, used)
    if evidence.get("schema") == COVERAGE:
        review = check_domain_coverage(domain, evidence, limits=cap)
        costs = review["reader_usage"]["cover"]
        for k in ("index_steps", "rank_steps", "affine_steps"):
            used[k] += costs.get(k, 0)
        _verified(review, used)
        used["members"] += review["covered"]
        used["groups"] += review["group_count"]
        used["evaluations"] += len(evidence["assessments"])
        return review["lower_bound"], review["upper_bound"], review["best_index"], review["best_source"]

    require(evidence.get("schema") == OPTIMUM, "expected an affine coverage or domain optimum proof")
    if not cap.max_evaluations:
        raise JSONLimitExceeded("member proof exceeds the remaining max_evaluations")
    policy = OptimumReaderLimits(domain=cap.cover.domain, bound=cap.bound, inspection=cap.inspection,
                                 program=cap.program, wire=cap.wire)
    review = check_domain_optimum(domain, evidence, limits=policy)
    used["index_steps"] += review["reader_usage"]["choice_steps"]
    used["chart_steps"] += review["reader_usage"]["chart_steps"]
    _verified(review, used)
    used["evaluations"] += 1
    return review["lower_bound"], review["upper_bound"], review["index"], review["source"]
