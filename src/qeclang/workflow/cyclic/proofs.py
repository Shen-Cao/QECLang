"""Verify cyclic proof imports against a lift under the workflow's remaining budgets."""
from qeclang.algebra.polynomial import ArithmeticBudget, WorkLimitExceeded
from qeclang.analysis.cyclic_quotient.chart import admit_chart
from qeclang.analysis.cyclic_quotient.distance.check import check_cyclic_distance
from qeclang.analysis.cyclic_quotient.distance.model import CyclicDistanceLimits
from qeclang.analysis.cyclic_quotient.logical_check import check_cyclic_logical
from qeclang.analysis.cyclic_quotient.low_weight.check import check_cyclic_low_weight
from qeclang.analysis.cyclic_quotient.low_weight.model import CyclicLowWeightLimits
from qeclang.analysis.cyclic_quotient.model import CyclicQuotientLimits
from qeclang.analysis.cyclic_quotient.trellis.geometry import CosetTrellisLimits


def _cap(value):
    """Workflow counters can exceed the standalone readers' 63-bit policy fields."""
    return min(value, 2**63 - 1)


def _quotient(limits, remaining):
    terms, indices = limits.max_symbolic_terms, limits.max_exclusion_indices
    if hasattr(limits, "artifacts"):
        terms = min(terms, limits.artifacts.max_lift_terms)
        indices = min(indices, limits.artifacts.max_low_weight_indices)
    return CyclicQuotientLimits(
        max_order=_cap(limits.max_lift_degree),
        max_terms=_cap(terms),
        max_steps=_cap(remaining("cyclic_algebra_steps")),
        max_input_sites=_cap(indices),
    )


def _checked(review):
    if review["status"] == "budget_exhausted":
        raise WorkLimitExceeded(review["reason"])
    if review["status"] != "checked":
        raise ValueError(review["reason"] or "invalid cyclic evidence")


def _orbit(lift, receipt, quotient, remaining, charge):
    transitions = _cap(remaining("cyclic_transitions"))
    visits = _cap(remaining("cyclic_state_visits"))
    policy = CyclicDistanceLimits(
        trellis=CosetTrellisLimits(quotient=quotient, max_transitions=transitions,
                                  max_state_visits=visits),
        max_algebra_steps=quotient.max_steps,
        max_transitions=transitions,
        max_state_visits=visits,
        max_orbit_steps=_cap(remaining("cyclic_orbit_steps")),
    )
    result = check_cyclic_distance(lift, receipt, limits=policy)
    for field in ("algebra_steps", "transitions", "state_visits", "orbit_steps"):
        charge("cyclic_" + field, result["usage"][field])
    return result


def verify_import(op, lift, chart_certificate, record, limits, remaining, charge):
    """Return a verified chart or a full Pauli interval on the supplied lift.

    Each independent reader checks the shared chart again and pays for it.
    A bounded producer claim is admissible when checked in full. A partial
    reader verdict must stop the import even if it retains a weaker interval.
    """
    quotient = _quotient(limits, remaining)
    if op == "lift.import_cyclic_chart":
        if record is not None:
            raise ValueError("chart import cannot include a separate proof record")
        budget = ArithmeticBudget(quotient.max_steps)
        try:
            return admit_chart(lift, chart_certificate, quotient, budget).certificate()
        finally:
            charge("cyclic_algebra_steps", budget.used)

    if type(record) is not dict or "chart_certificate" in record:
        raise ValueError("expected a compact cyclic receipt without a chart")
    receipt = {**record, "chart_certificate": chart_certificate}
    if op == "lift.import_cyclic_logical":
        result = check_cyclic_logical(lift, receipt, limits=quotient)
        charge("cyclic_algebra_steps", result["steps"])
        _checked(result)
        if result["kind"] != "logical":
            raise ValueError("distance requires a nonzero cyclic logical class")
        # Odd overlap of two closed operators proves both classes nontrivial.
        return 1, min(result["weight"], result["dual_weight"])
    if op == "lift.import_cyclic_low_weight":
        policy = CyclicLowWeightLimits(
            quotient=quotient,
            max_steps=_cap(remaining("exclusion_verify_steps")),
            max_obligations=quotient.max_input_sites,
        )
        result = check_cyclic_low_weight(lift, receipt, limits=policy)
        charge("cyclic_algebra_steps", result["chart_steps"])
        charge("exclusion_verify_steps", result["steps"])
    elif op == "lift.import_cyclic_distance":
        result = _orbit(lift, receipt, quotient, remaining, charge)
    else:
        raise ValueError("unsupported cyclic proof import")
    _checked(result)
    return result["lower_bound"], result["upper_bound"]
