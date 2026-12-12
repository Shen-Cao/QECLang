"""Score a scalar cyclic lift from its independently admitted portfolio evidence."""
from dataclasses import asdict, replace

from qeclang.analysis.cyclic_quotient.physical import keys, require
from qeclang.constructions import LiftedProduct
from qeclang.constructions.records import fingerprint
from qeclang.workflow import InspectionLimits, ProgramLimits
from qeclang.workflow.budget import CYCLIC_COUNTERS
from qeclang.workflow.json_input import JSONLimitExceeded, canonical_json, validate_json_data
from ..cyclic_portfolio import (
    DEFAULT_INSPECTION, CyclicPortfolioLimits, certify_cyclic_portfolio, check_cyclic_portfolio,
)
from ..cyclic_portfolio.model import empty
from .score_policy import check_history


SCHEMA = "qeclang.portfolio_representative.v1"
_SUMMARY = ("status", "objective", "k", "pauli")
_FIELDS = ("schema", "representative", "production_steps", "receipt", *_SUMMARY)


def _summary(status, k=None, pauli=None, objective=None):
    return dict(status=status, k=k, pauli=pauli, objective=objective)


def _identity(lift):
    if not isinstance(lift, LiftedProduct):
        raise TypeError("portfolio scoring requires a LiftedProduct")
    if any(order.bit_length() > 4096 for order in lift.a.orders):
        raise JSONLimitExceeded("representative exceeds portable group order width")
    return fingerprint(lift)


def _initial_reader(limits):
    """Use trusted local limits for the producer's separate scientific check."""
    run, program = limits.execution, limits.program
    artifacts = replace(DEFAULT_INSPECTION.artifacts, max_bytes=run.max_artifact_bytes,
                        max_axis=run.max_axis, max_matrix_bits=run.max_matrix_bits,
                        max_validation_work=run.max_validation_work, max_lift_sites=program.max_symbolic_sites,
                        max_lift_group_size=program.max_group_size, max_lift_terms=program.max_seed_terms,
                        max_low_weight_indices=run.max_exclusion_indices)
    counters = (*CYCLIC_COUNTERS, "lift_comparison_units", "exclusion_verify_steps",
                "exclusion_indices", "symbolic_terms", "lift_degree")
    return replace(DEFAULT_INSPECTION, artifacts=artifacts,
                   **{"max_" + name: getattr(run, "max_" + name) for name in counters})


def _verified(lift, receipt, historical, limits, program_limits, usage):
    review = check_cyclic_portfolio(lift, receipt, limits=limits, program_limits=program_limits)
    usage.update(review["reader_usage"] or {})
    if review["status"] == "budget_exhausted":
        raise JSONLimitExceeded(review["reason"])
    require(review["status"] in ("checked", "no_evidence"), review["reason"] or "invalid portfolio")
    require(canonical_json(receipt["limits"]) == canonical_json(asdict(historical)),
            "portfolio policy differs from this trial's allowance")
    scalar = lift.a.shape == lift.b.shape == (1, 1) and len(lift.a.orders) == 1
    require((receipt["status"] == "unsupported") == (not scalar), "incorrect portfolio source domain")
    if not scalar:
        require(not receipt["attempts"], "unsupported construction reports cyclic search")
        return _summary("unsupported")

    check_history(lift, receipt, historical, program_limits, usage)
    if review["status"] == "no_evidence":
        return _summary("budget_exhausted")
    if review["result_status"] == "no_logicals":
        return _summary("no_logicals", k=0)

    # Each check has one translated copy of each seed in disjoint blocks.
    # Each site participates once per term across the two check sectors.
    degree = sum(len(seed.rows[0][0].terms) for seed in (lift.a, lift.b))
    pauli = {key: review[key] for key in ("lower_bound", "upper_bound", "distance")}
    pauli["status"] = review["result_status"]
    k = review["k"]
    return _summary("scored", k, pauli, [k, pauli["lower_bound"], -degree, -degree])


def evaluate_portfolio_representative(lift, *, limits=CyclicPortfolioLimits()):
    """Evaluate and independently check an interval before releasing an objective."""
    if not isinstance(limits, CyclicPortfolioLimits):
        raise TypeError("expected CyclicPortfolioLimits")
    representative = _identity(lift)
    receipt = certify_cyclic_portfolio(lift, limits=limits)
    try:
        summary = _verified(lift, receipt, limits, _initial_reader(limits), limits.program, {})
    except JSONLimitExceeded as exc:
        receipt = {**receipt, **empty(), "program": None, "run": None, "status": "budget_exhausted",
                   "reason": f"initial portfolio inspection refused: {exc}"}
        summary = _summary("budget_exhausted")
    return dict(schema=SCHEMA, representative=representative, receipt=receipt,
                production_steps=receipt["steps"], **summary)


def inspect_portfolio_representative(lift, score, *, historical, limits=DEFAULT_INSPECTION,
                                     program_limits=ProgramLimits()):
    """Check a saved score under a fresh reader policy without producing evidence.

    Historical constraints are consistency checks on the retained accounting.
    They supply no verification budget or guarantee of actual expenditure.
    """
    usage = {}
    try:
        if (not isinstance(historical, CyclicPortfolioLimits) or not isinstance(limits, InspectionLimits)
                or not isinstance(program_limits, ProgramLimits)):
            raise TypeError("expected historical portfolio limits and independent reader limits")
        validate_json_data(score, limits=limits.record)
        require(keys(score, _FIELDS) and score["schema"] == SCHEMA
                and score["representative"] == _identity(lift), "invalid representative or score schema")
        receipt = score["receipt"]
        require(type(receipt) is dict and type(score["production_steps"]) is int
                and score["production_steps"] == receipt["steps"], "inconsistent production steps")
        summary = _verified(lift, receipt, historical, limits, program_limits, usage)
        require(canonical_json(summary) == canonical_json({k: score[k] for k in _SUMMARY}),
                "score differs from inspected portfolio and symbolic locality")
        return dict(reader_status="checked", reason=receipt["reason"], reader_usage=usage, **summary)
    except JSONLimitExceeded as exc:
        status, reason = "budget_exhausted", str(exc)
    except (KeyError, TypeError, ValueError) as exc:
        status, reason = "invalid_record", str(exc)
    return dict(reader_status=status, reason=reason, reader_usage=usage, **_summary(status))


__all__ = ["evaluate_portfolio_representative", "inspect_portfolio_representative"]
