"""Combine one admitted member's distance with a ceiling for the entire domain."""
from copy import deepcopy

from qeclang.analysis.cyclic_quotient.physical import keys, require
from qeclang.analysis.divisor_bound import check_divisor_bound
from qeclang.constructions import records
from qeclang.constructions.cyclic_domain import CyclicDivisorSpec, check_cyclic_choice
from qeclang.workflow.json_input import JSONLimitExceeded, validate_json_data
from ..cyclic_portfolio import check_cyclic_portfolio
from .model import OptimumReaderLimits


SCHEMA = "qeclang.cyclic_domain_optimum.v1"
INSPECTION = "qeclang.cyclic_domain_optimum_inspection.v1"
_FACTS = ("size", "index", "n", "k", "source", "lower_bound", "upper_bound", "maximum",
          "member_lower", "member_upper", "member_distance")
_PROOFS = ("choice", "bound", "portfolio")
_GAP = "verified member lower bound is below the domain ceiling"


def _report(spec, limits, *, inspect=False):
    if not isinstance(spec, CyclicDivisorSpec) or not isinstance(limits, OptimumReaderLimits):
        raise TypeError("expected CyclicDivisorSpec and OptimumReaderLimits")
    usage = dict(choice_steps=0, chart_steps=0, bound_steps=0, workflow={})
    row = dict(schema=INSPECTION if inspect else SCHEMA, spec=spec.to_dict(),
               status="invalid_record", reason=None, reader_usage=usage, **dict.fromkeys(_FACTS))
    if inspect:
        row["result_status"] = None
    else:
        row.update(dict.fromkeys(_PROOFS))
    return row


def _checked(review, label):
    if review["status"] == "budget_exhausted":
        raise JSONLimitExceeded(review["reason"])
    require(review["status"] == "checked", review["reason"] or f"missing {label} evidence")


def _derive(spec, proofs, limits, usage):
    member = check_cyclic_choice(spec, proofs["choice"], limits=limits.domain)
    usage.update(choice_steps=member["steps"], chart_steps=member["chart_steps"])
    _checked(member, "domain choice")
    require(member["k"] > 0, "a domain optimum needs a member with positive logical dimension")

    bound = check_divisor_bound(spec, proofs["bound"], limits=limits.bound)
    usage["bound_steps"] = bound["steps"]
    _checked(bound, "domain ceiling")

    # Reconstruct the exact ordered lift admitted by the independent choice reader.
    policy = records.ConstructionLimits(max_factors=1, max_order=spec.order, max_group_size=spec.order,
                                       max_sites=2 * spec.order, max_rows=1, max_columns=1, max_entries=2,
                                       max_terms=spec.weight_a + spec.weight_b, max_exponent=spec.order)
    lift = records.from_dict(proofs["choice"]["construction"], limits=policy)
    assessment = check_cyclic_portfolio(lift, proofs["portfolio"], limits=limits.inspection,
                                        program_limits=limits.program)
    usage["workflow"] = assessment["reader_usage"] or {}
    _checked(assessment, "member distance")
    require(all(member[key] == assessment[key] for key in ("source", "n", "k", "rank_x", "rank_z")),
            "member and portfolio identify different constructions or dimensions")

    # A logical exhibited on just this member cannot cap any other member.
    lo, ceiling = assessment["lower_bound"], bound["upper_bound"]
    hi = min(assessment["upper_bound"], ceiling)
    require(lo <= hi, "member lower bound contradicts the checked domain ceiling")
    return dict(status="optimal" if lo == ceiling else "bounded", lower_bound=lo, upper_bound=ceiling,
                maximum=lo if lo == ceiling else None, member_lower=lo, member_upper=hi,
                member_distance=lo if lo == hi else None,
                **{key: member[key] for key in ("size", "index", "source", "n", "k")})


def certify_domain_optimum(spec, choice, bound, portfolio, *, limits=OptimumReaderLimits()):
    """Certify an interval for the maximum over positive-dimensional members.

    No search, domain index or producer is needed. Only fully admitted proofs
    are retained. The member itself witnesses that the maximization set exists.
    """
    out = _report(spec, limits)
    try:
        proofs = dict(choice=choice, bound=bound, portfolio=portfolio)
        validate_json_data(proofs, limits=limits.wire)
        proofs = deepcopy(proofs)
        facts = _derive(spec, proofs, limits, out["reader_usage"])
        result = {**out, **facts, **proofs, "reason": _GAP if facts["status"] == "bounded" else None}
        return validate_json_data(result, limits=limits.wire)
    except JSONLimitExceeded as exc:
        out.update(status="budget_exhausted", reason=str(exc))
    except (KeyError, TypeError, ValueError) as exc:
        out.update(reason=str(exc))
    return out


def _header(spec, row, expected):
    require(keys(row, expected) and row["schema"] == SCHEMA
            and CyclicDivisorSpec.from_dict(row["spec"]) == spec, "invalid optimum envelope or domain")
    usage = row["reader_usage"]
    require(keys(usage, expected["reader_usage"]) and type(usage["workflow"]) is dict
            and all(type(usage[k]) is int and usage[k] >= 0 for k in ("choice_steps", "chart_steps", "bound_steps"))
            and all(type(v) is int and v >= 0 for v in usage["workflow"].values()),
            "invalid historical optimum reader usage")
    if row["status"] in ("budget_exhausted", "invalid_record"):
        require(type(row["reason"]) is str and row["reason"]
                and all(row[k] is None for k in (*_FACTS, *_PROOFS)), "refusal carries optimum evidence")
        return False
    require((row["status"] == "optimal" and row["reason"] is None)
            or (row["status"] == "bounded" and type(row["reason"]) is str and row["reason"]),
            "invalid optimum status or reason")
    return True


def check_domain_optimum(spec, receipt, *, limits=OptimumReaderLimits()):
    """Rebuild the domain and member intervals under independent reader limits."""
    out = _report(spec, limits, inspect=True)
    try:
        validate_json_data(receipt, limits=limits.wire)
        if not _header(spec, receipt, _report(spec, limits)):
            return {**out, "status": "no_evidence", "reason": "no retained optimum proof"}
        facts = _derive(spec, receipt, limits, out["reader_usage"])
        require(all(type(receipt[k]) is type(v) and receipt[k] == v for k, v in facts.items()),
                "declared optimum differs from the checked member or domain ceiling")
        require(receipt["reader_usage"] == out["reader_usage"], "inconsistent optimum proof work")
        out.update(facts)
        out.update(status="checked", result_status=facts["status"])
    except JSONLimitExceeded as exc:
        out.update(status="budget_exhausted", reason=str(exc))
    except (KeyError, TypeError, ValueError) as exc:
        out.update(reason=str(exc))
    return out


__all__ = ["certify_domain_optimum", "check_domain_optimum"]
