"""Budgeted strategy selection and execution of the retained proof graph."""
from dataclasses import asdict, replace

from qeclang.algebra.polynomial import ArithmeticBudget, WorkLimitExceeded
from qeclang.analysis.binomial_distance import BinomialLimits, certify_binomial_distance
from qeclang.analysis.cyclic_quotient import CyclicQuotientLimits, certify_cyclic_quotient
from qeclang.constructions import LiftedProduct
from qeclang.constructions.cyclic_components import (
    ComponentLimits, admit_cyclic_components, factor_cyclic_components,
)
from qeclang.workflow import execute
from qeclang.workflow.json_input import JSONLimitExceeded
from qeclang.workflow.lift_relations import comparison_units
from . import symbolic
from .graph import EvidenceGraph
from .model import FACTS, SCHEMA, CyclicPortfolioLimits, Production, empty
from .physical import physical_search


def _factor(lift, work):
    config = work.limits
    caps = ComponentLimits(max_steps=work.remaining, max_integer_bits=config.program.max_integer_bits,
                           max_terms=min(config.execution.max_symbolic_terms, config.program.max_seed_terms, 2**63-1))
    result = factor_cyclic_components(lift, limits=caps)
    work.record("factor", result["status"], result["steps"], result["reason"], copies=result["copies"])
    if result["status"] != "factored":
        raise WorkLimitExceeded(result["reason"])
    budget = ArithmeticBudget(work.remaining)
    try:
        relation = admit_cyclic_components(lift, result["certificate"], limits=caps, budget=budget)
    except WorkLimitExceeded as exc:
        work.record("admit_factor", "budget_exhausted", budget.used, str(exc))
        raise
    work.record("admit_factor", "checked", budget.used)
    if budget.used > config.execution.max_lift_comparison_units:
        work.record("normalize", "skipped", 0, "factor check exceeds execution comparison allowance")
        return None
    return relation


def _physical(child, rank, graph, work):
    physical, run = work.limits.physical, work.limits.execution
    terms = sum(len(seed.rows[0][0].terms) for seed in (child.a, child.b))
    factor_cost = next((r["steps"] for r in work.attempts if r["method"] == "admit_factor"), 0)
    comparisons = comparison_units(child) + (factor_cost if graph.project else 0)
    transfers = len(graph.outputs) + 2 if graph.project else 1
    if (run.max_blocks < 4 or 2*terms > run.max_symbolic_terms
            or comparisons > run.max_lift_comparison_units or transfers > run.max_transports):
        work.record("lower", "skipped", 0, "physical expansion or claim would exceed execution limits")
        return
    limits = replace(physical, max_axis=min(physical.max_axis, run.max_axis),
                     max_matrix_bits=min(physical.max_matrix_bits, run.max_matrix_bits, run.max_exclusion_bits),
                     regions=physical.regions if run.max_witness_imports else 0,
                     max_indices=min(physical.max_indices, run.max_exclusion_indices))
    result = physical_search(child, rank, graph.lower, graph.upper, limits=limits, max_steps=work.remaining)
    before = work.steps
    for attempt in result["attempts"]:
        work.record(**attempt)
    if work.steps - before != result["steps"]:
        raise ArithmeticError("physical attempt costs disagree with total")
    graph.physical(result)


def _plan(lift, work):
    policy = work.limits.execution
    sizes = tuple(len(seed.rows[0][0].terms) for seed in (lift.a, lift.b))
    if 1 in sizes or sizes == (0, 0):
        if work.remaining < 1 + sum(sizes) or sum(sizes) > policy.max_symbolic_terms:
            raise WorkLimitExceeded("elementary seed admission exceeds production limits")
        work.record("elementary", "applicable", 1 + sum(sizes))
        graph = EvidenceGraph(lift, None, work)
        graph.elementary(sizes == (0, 0))
        return graph
    if sizes == (2, 2) and policy.max_lift_comparison_units:
        period_limits = BinomialLimits(max_steps=work.remaining, max_integer_bits=work.limits.program.max_integer_bits)
        period = certify_binomial_distance(lift, limits=period_limits)
        work.record("binomial", period["status"], period["steps"], period["reason"])
        if period["status"] == "exact" and period["steps"] <= policy.max_lift_comparison_units:
            graph = EvidenceGraph(lift, None, work)
            if graph.binomial(period["certificate"]):
                return graph

    relation = _factor(lift, work) if policy.max_transports and policy.max_lift_comparison_units else None
    graph = EvidenceGraph(lift, relation.certificate() if relation else None, work)
    child = relation.child if relation else lift
    quotient = CyclicQuotientLimits(max_steps=work.remaining, max_order=policy.max_lift_degree,
                                    max_terms=min(policy.max_symbolic_terms, 2**63-1),
                                    max_output_sites=min(policy.max_exclusion_indices, 2**63-1))
    result = certify_cyclic_quotient(child, limits=quotient)
    work.record("chart", result["status"], result["steps"], result["reason"])
    if result["status"] != "certified":
        return graph
    chart = result["certificate"]
    if not graph.baseline(chart):
        return graph
    if graph.lower != graph.upper and policy.max_exclusion_verify_steps:
        symbolic.exclusions(child, chart, quotient, graph, work)
    if graph.lower != graph.upper:
        symbolic.probes(child, chart, quotient, graph, work)
    if graph.lower != graph.upper:
        symbolic.orbits(child, chart, quotient, graph, work)
    if graph.lower != graph.upper:
        _physical(child, result["rank_x"], graph, work)
    return graph


def _retain(out, program, limits):
    run = execute(program, limits=limits.execution)
    if run["status"] not in ("completed", "budget_exhausted"):
        raise ArithmeticError("portfolio produced inadmissible evidence: " + run["trace"][-1]["reason"])
    if not run["outputs"]:
        out.update(status="budget_exhausted", reason=run["trace"][-1]["reason"])
        return
    # Every declared output is a cumulative claim on the parent. A later
    # execution stop cannot promote an interval past the last completed one.
    selected = next(name for name in reversed(program.outputs) if name in run["outputs"])
    claim = run["artifacts"][run["outputs"][selected]]["payload"]
    out.update(status=claim["status"], claim_node=selected, program=program.to_dict(), run=run,
               **{k: claim[k] for k in FACTS})
    if run["status"] != "completed":
        out["reason"] = run["trace"][-1]["reason"]
    elif claim["status"] == "bounded":
        out["reason"] = "checked bounds remain separated under the selected portfolio limits"


def certify_cyclic_portfolio(lift, *, limits=CyclicPortfolioLimits()):
    """Produce a source-bound interval and its self-contained verification program.

    All search attempts, including discarded witnesses and interrupted layers,
    spend from one producer allowance. Executing the retained proof nodes uses
    a separate verifier policy. Only a verified parent output can supply facts.
    """
    work = Production(limits)
    out = dict(schema=SCHEMA, status="budget_exhausted", reason=None, program=None, run=None,
               limits=asdict(limits), attempts=work.attempts, steps=0, **empty())
    try:
        if not isinstance(lift, LiftedProduct):
            raise TypeError("expected a LiftedProduct")
        if lift.a.shape != (1, 1) or lift.b.shape != (1, 1) or len(lift.a.orders) != 1:
            out.update(status="unsupported", reason="portfolio requires scalar seeds over one cyclic factor")
        else:
            graph = _plan(lift, work)
            if graph.program is None:
                out["reason"] = work.attempts[-1]["reason"] or "no retained parent proof"
            else:
                _retain(out, graph.program, limits)
    except (WorkLimitExceeded, JSONLimitExceeded) as exc:
        out.update(status="budget_exhausted", reason=str(exc))
    out["steps"] = work.steps
    return out
