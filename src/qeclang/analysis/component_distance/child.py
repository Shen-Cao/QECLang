"""Finite component evidence and independent admission of its parameters."""
from copy import deepcopy
from dataclasses import dataclass

from qeclang.algebra.polynomial import ArithmeticBudget, WorkLimitExceeded
from qeclang.constructions.cyclic_components import UnsupportedComponents
from ..binomial_distance import certify_binomial_distance, check_binomial_distance
from ..cyclic_quotient import certify_cyclic_quotient
from ..cyclic_quotient.chart import admit_chart
from ..cyclic_quotient.distance import certify_cyclic_distance
from ..cyclic_quotient.distance.check import check_cyclic_distance
from ..cyclic_quotient.distance.evidence import FIELDS as ORBIT_FIELDS
from ..cyclic_quotient.physical import keys, row_offsets
from ..cyclic_quotient.trellis.evidence import raw_attainment
from .model import CHILD_SCHEMA, claim

UPPER_SCHEMA = "qeclang.component_child_upper.v1"


@dataclass
class ChildReview:
    claim: dict
    evidence: dict
    interrupted: str | None = None


def choose_backend(relation, backend):
    if backend not in ("auto", "orbit", "quotient", "binomial", "analytic"):
        raise ValueError("unknown component backend")
    if backend == "auto":
        counts = (len(relation.a_support), len(relation.b_support))
        if counts == (0, 0) or 1 in counts:
            return "analytic"
        return "binomial" if counts == (2, 2) else "orbit"
    return "orbit" if backend == "quotient" else backend


def _rule(relation):
    if len(relation.a_support) == 1 or len(relation.b_support) == 1:
        return "monomial_unit"
    if not relation.a_support and not relation.b_support:
        return "free_qubits"
    raise UnsupportedComponents("analytic component rule requires empty seeds or a monomial unit")


def pack(relation, backend, chart=None, proof=None):
    return dict(schema=CHILD_SCHEMA, source=relation.child_fingerprint, backend=backend, chart=chart, proof=proof)


def _require_success(record, expected):
    if record["status"] == "budget_exhausted":
        raise WorkLimitExceeded(record["reason"])
    if record["status"] == "unsupported":
        raise UnsupportedComponents(record["reason"])
    if record["status"] != expected:
        raise ValueError(record.get("reason") or "component backend returned invalid evidence")


def produce(relation, backend, limits, usage):
    if backend == "analytic":
        return pack(relation, backend, proof=_rule(relation))
    child = relation.child
    if backend == "binomial":
        result = certify_binomial_distance(child, limits=limits.binomial)
        usage["binomial_steps"] = result["steps"]
        _require_success(result, "exact")
        return pack(relation, backend, proof=result["certificate"])

    chart = certify_cyclic_quotient(child, limits=limits.orbit.trellis.quotient)
    usage["chart_steps"] = chart["steps"]
    _require_success(chart, "certified")
    certificate = chart["certificate"]
    if chart["k"] == 0:
        return pack(relation, backend, chart=certificate)
    orbit = certify_cyclic_distance(child, certificate, limits=limits.orbit)
    usage["orbit"] = orbit["usage"]
    if orbit["status"] == "budget_exhausted":
        return pack(relation, backend, chart=certificate)
    if orbit["status"] not in ("exact", "bounded", "no_logicals"):
        raise ValueError(orbit.get("reason") or "invalid child orbit assessment")
    compact = {key: value for key, value in orbit.items() if key != "chart_certificate"}
    return pack(relation, backend, chart=certificate, proof=compact)


def _chart_review(relation, chart_wire, proof, limits, usage):
    child = relation.child
    policy = limits.orbit.trellis.quotient
    budget = ArithmeticBudget(policy.max_steps)
    try:
        chart = admit_chart(child, chart_wire, policy, budget)
        evidence = pack(relation, "orbit", chart=chart.certificate())
        if not chart.k:
            if proof is not None:
                raise ValueError("a zero-dimensional component cannot have an upper witness")
            return ChildReview(claim(chart.order, chart.rank_x, chart.rank_z), evidence)
        sector = chart.sectors["z"]
        upper = sector.s_prime.bit_count() + sector.t_prime.bit_count()
        if proof is not None:
            if not keys(proof, ("schema", "coordinates", "boundary_multiplier", "weight")) or proof["schema"] != UPPER_SCHEMA:
                raise ValueError("invalid component upper-witness envelope")
            item = raw_attainment(chart, "z", proof["coordinates"], proof["boundary_multiplier"], proof["weight"],
                                  row_offsets(child)["z"], budget)
            if not any(item.coordinates):
                raise ValueError("component upper witness has zero logical class")
            if item.weight < upper:
                upper = item.weight
                evidence["proof"] = dict(schema=UPPER_SCHEMA, coordinates=[hex(v) for v in item.coordinates],
                                         boundary_multiplier=hex(item.rho), weight=upper)
        lower = 2 if relation.a_support and relation.b_support else 1
        return ChildReview(claim(chart.order, chart.rank_x, chart.rank_z, lower, upper), evidence)
    finally:
        usage["chart_steps"] += budget.used


def _orbit_review(relation, evidence, limits, usage):
    chart, proof = evidence["chart"], evidence["proof"]
    if proof is None or type(proof) is dict and proof.get("schema") == UPPER_SCHEMA:
        return _chart_review(relation, chart, proof, limits, usage)
    if not keys(proof, tuple(k for k in ORBIT_FIELDS if k != "chart_certificate")):
        raise ValueError("invalid compact child orbit report")
    if (proof["source"] != relation.child_fingerprint or type(proof["n"]) is not int
            or proof["n"] != 2*relation.child_order or proof["status"] not in ("bounded", "exact", "no_logicals")):
        raise ValueError("orbit evidence does not identify the normalized child")
    check = check_cyclic_distance(relation.child, {**proof, "chart_certificate": chart}, limits=limits.orbit)
    usage["orbit"] = check["usage"]
    if check["status"] == "budget_exhausted":
        # The chart by itself proves a dimension and, for k>0, the Q=1 upper.
        # A winning physical word already checked by the orbit reader can strengthen it.
        winner = {**check["winner"], "schema": UPPER_SCHEMA} if check["attainable"] else None
        try:
            fallback = _chart_review(relation, chart, winner, limits, usage)
        except WorkLimitExceeded:
            if not check["attainable"]:
                raise
            n, k, upper = check["n"], check["k"], check["upper_bound"]
            rank = (n-k)//2  # Same ranks by cyclic block swap and inversion.
            lower = 2 if relation.a_support and relation.b_support else 1
            fallback = ChildReview(claim(relation.child_order, rank, rank, lower, upper),
                                   pack(relation, "orbit", chart=deepcopy(chart), proof=winner))
        fallback.interrupted = check["reason"]
        return fallback
    _require_success(check, "checked")
    n, k = check["n"], check["k"]
    rank = (n-k)//2
    if k:
        lower = max(check["lower_bound"], 2 if relation.a_support and relation.b_support else 1)
        facts = claim(relation.child_order, rank, rank, lower, check["upper_bound"])
    else:
        facts = claim(relation.child_order, rank, rank)
    return ChildReview(facts, deepcopy(evidence))


def inspect_child(relation, evidence, limits, usage):
    if (not keys(evidence, ("schema", "source", "backend", "chart", "proof"))
            or evidence["schema"] != CHILD_SCHEMA or evidence["source"] != relation.child_fingerprint):
        raise ValueError("component evidence is missing or belongs to a different normalized construction")
    backend = evidence["backend"]
    if backend == "orbit":
        return _orbit_review(relation, evidence, limits, usage)
    if evidence["chart"] is not None:
        raise ValueError("unexpected quotient chart in component evidence")
    order = relation.child_order
    if backend == "analytic":
        rule = _rule(relation)
        if evidence["proof"] != rule:
            raise ValueError("analytic rule disagrees with the actual child supports")
        facts = claim(order, order, order) if rule == "monomial_unit" else claim(order, 0, 0, 1, 1)
    elif backend == "binomial":
        check = check_binomial_distance(relation.child, evidence["proof"], limits=limits.binomial)
        usage["binomial_steps"] = check["steps"]
        _require_success(check, "checked")
        facts = claim(order, check["rank_x"], check["rank_z"], check["distance"], check["distance"])
    else:
        raise ValueError("unknown child evidence backend")
    return ChildReview(facts, deepcopy(evidence))
