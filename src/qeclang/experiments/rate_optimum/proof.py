"""Bound the greatest distance at fixed order, seed weights and minimum k."""
from copy import deepcopy

from qeclang.algebra.polynomial import ArithmeticBudget, WorkLimitExceeded
from qeclang.analysis.cyclic_quotient.physical import keys, require
from qeclang.constructions.cyclic_domain import CyclicDivisorSpec
from qeclang.constructions.cyclic_rate import CyclicRateSpec
from qeclang.workflow.json_input import JSONLimitExceeded, canonical_json, validate_json_data
from ..rate_screen import check_rate_screen
from ..rate_screen.model import summarize
from .admission import verify_domain
from .dimensions import dimension_facts
from .model import FACTS, SCHEMA, RateOptimumLimits, report


def _position(spec, proof, by_divisor):
    require(type(proof) is dict and "spec" in proof, "missing divisor domain specification")
    domain = CyclicDivisorSpec.from_dict(proof["spec"])
    require((domain.order, domain.weight_a, domain.weight_b) == (spec.order, spec.weight_a, spec.weight_b)
            and domain.anchored and domain.divisor in by_divisor,
            "evidence must describe an anchored minimal domain of this rate screen")
    return domain, by_divisor[domain.divisor]


def _derive(spec, screen, evidence, target, limits, used):
    require(type(evidence) is list, "domain evidence must be a list")
    if len(evidence) > limits.max_evidence:
        raise JSONLimitExceeded("too many proofs for max_evidence")
    checked = check_rate_screen(spec, screen, target=target, limits=limits.screen)
    used["screen"] = checked["usage"]
    if checked["status"] == "budget_exhausted":
        raise JSONLimitExceeded(checked["reason"])
    require(checked["status"] == "checked", checked["reason"] or "missing verified rate screen")

    census = screen["census"]
    groups = checked["groups"]
    by_divisor = {int(census["domains"][index]["divisor"], 16): j
                  for j, group in enumerate(groups) for index, _, _ in group["maps"]}
    rows = [dict(group_index=i, lower_bound=None, upper_bound=group["upper_bound"], evidence_index=None)
            for i, group in enumerate(groups)]
    best = best_index = best_group = best_source = None
    for i, proof in enumerate(evidence):
        domain, j = _position(spec, proof, by_divisor)
        require(rows[j]["evidence_index"] is None, "more than one proof for a unit group")
        low, high, index, source = verify_domain(domain, proof, limits.coverage, used)
        rows[j]["evidence_index"] = i
        if low is None:
            continue
        ceiling = min(high, rows[j]["upper_bound"])
        require(low <= ceiling, "domain evidence contradicts the common unit-group bound")
        rows[j].update(lower_bound=low, upper_bound=ceiling)
        groups[j]["upper_bound"] = ceiling
        if best is None or low > best:
            best, best_index, best_group, best_source = low, index, j, source

    # Count disjoint exact gcd classes, including any overlap between improved domains.
    budget = ArithmeticBudget(limits.screen.max_class_steps)
    try:
        facts = summarize(spec, census, groups, checked["target"], budget)
    finally:
        used["class_steps"] = budget.used
    if not facts["positive_pairs"]:
        require(best is None, "member evidence contradicts an empty positive rate population")
        status = "empty"
    else:
        # The census proves existence. Nonempty seed patterns detect all singleton errors.
        floor = 2 if spec.weight_a and spec.weight_b else 1
        best = max(floor, best or 0)
        require(best <= facts["upper_bound"], "rate bounds contradict the supplied member")
        status = "optimal" if best == facts["upper_bound"] else "bounded"
        if best >= checked["target"]:
            facts["verdict"] = "attained"
    maximum = best if status == "optimal" else None
    try:
        facts.update(dimension_facts(spec, census, groups, evidence, rows, maximum, budget))
    finally:
        used["class_steps"] = budget.used
    return dict(**facts, status=status, target=checked["target"], lower_bound=best,
                maximum=maximum, best_index=best_index,
                best_group=best_group, best_source=best_source, groups=rows)


def certify_rate_optimum(spec, screen, evidence, *, limits=RateOptimumLimits()):
    """Verify and compose a screen and at most one distance proof per substitution group."""
    out = report(spec, limits)
    try:
        if type(evidence) is list and len(evidence) > limits.max_evidence:
            raise JSONLimitExceeded("too many proofs for max_evidence")
        validate_json_data([screen, evidence], limits=limits.wire)
        screen, evidence = deepcopy((screen, evidence))
        facts = _derive(spec, screen, evidence, None, limits, out["reader_usage"])
        result = {**out, **facts, "screen": screen, "evidence": evidence}
        return validate_json_data(result, limits=limits.wire)
    except (JSONLimitExceeded, WorkLimitExceeded) as exc:
        out.update(status="budget_exhausted", reason=str(exc))
    except (TypeError, ValueError, KeyError) as exc:
        out.update(reason=str(exc))
    return out


def check_rate_optimum(spec, receipt, *, target=None, limits=RateOptimumLimits()):
    """Re-establish every domain premise and the overall conclusion without new search."""
    out = report(spec, limits, inspect=True)
    try:
        validate_json_data(receipt, limits=limits.wire)
        require(keys(receipt, report(spec, limits)) and receipt["schema"] == SCHEMA
                and CyclicRateSpec.from_dict(receipt["spec"]) == spec, "invalid rate optimum envelope")
        if receipt["status"] in ("budget_exhausted", "invalid_record"):
            require(all(receipt[k] is None for k in (*FACTS, "screen", "evidence"))
                    and type(receipt["reason"]) is str and receipt["reason"], "refusal contains claims")
            return {**out, "status": "no_evidence", "reason": "no retained rate proof"}
        require(receipt["reason"] is None, "unexpected reason on successful rate proof")
        facts = _derive(spec, receipt["screen"], receipt["evidence"], target, limits, out["reader_usage"])
        require(all(canonical_json(receipt[k]) == canonical_json(v) for k, v in facts.items()),
                "rate optimum summary differs from the verified domain bounds")
        require(canonical_json(out["reader_usage"]) == canonical_json(receipt["reader_usage"]),
                "inconsistent rate verification charges")
        out.update(facts)
        out.update(status="checked", result_status=facts["status"])
    except (JSONLimitExceeded, WorkLimitExceeded) as exc:
        out.update(status="budget_exhausted", reason=str(exc))
    except (TypeError, ValueError, KeyError) as exc:
        out.update(reason=str(exc))
    return out
