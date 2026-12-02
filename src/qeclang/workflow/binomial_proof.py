"""Bounded import and instance claims for structural binomial distance certificates."""
from qeclang.algebra.polynomial import WorkLimitExceeded
from .budget import BudgetExceeded
from .json_input import JSONLimitExceeded, validate_json_data
from .lift_inspection import InspectionQuota
from .relations import RelationError


def admit_certificate(value, max_integer_bits):
    from qeclang.analysis.binomial_distance import validate_binomial_certificate
    try:
        validate_binomial_certificate(value, max_integer_bits=max_integer_bits)
    except WorkLimitExceeded as error:
        raise JSONLimitExceeded(str(error)) from error
    return value


def certificate_payload(value, limits):
    validate_json_data(value, limits=limits)
    return admit_certificate(value, limits.max_integer_bits)


def _check(lift, certificate, max_steps, max_integer_bits, max_factors):
    from qeclang.analysis.binomial_distance import BinomialLimits, check_binomial_distance
    policy = BinomialLimits(max_steps=min(max_steps, 2**63-1), max_integer_bits=max_integer_bits,
                            max_factors=min(max_factors, 2**63-1))
    return check_binomial_distance(lift, certificate, limits=policy)


class _VerificationLimit(BudgetExceeded):
    def __init__(self, reason):
        self.detail = {"resource": "binomial_verification"}
        Exception.__init__(self, reason)


def execute_import(lift, certificate, ledger, program_limits):
    checked = _check(lift, certificate, ledger.remaining("lift_comparison_units"),
                     program_limits.max_integer_bits, program_limits.max_group_factors)
    ledger.charge("lift_comparison_units", checked["steps"])
    if checked["status"] == "budget_exhausted":
        raise _VerificationLimit(checked["reason"])
    if checked["status"] != "checked":
        raise RelationError(checked["reason"] or "binomial distance import failed verification")
    return certificate


def instance_claim(certificate):
    claim = certificate["claim"]
    return {"scope": "instance", "predicate": "structural_css_distance", "source": certificate["source"],
            "sector": "pauli", "value": claim["distance"], **claim}


def inspect_import(node, lift, value, key, reader):
    if value != node.params["certificate"]:
        raise RelationError("structural distance certificate differs from the import instruction")
    checked = _check(lift, value, reader.lifts.remaining_comparison_units,
                     min(reader.limits.record.max_integer_bits, reader.limits.artifacts.max_integer_bits),
                     reader.limits.artifacts.max_lift_factors)
    reader.lifts.remaining_comparison_units -= checked["steps"]
    if checked["status"] == "budget_exhausted":
        raise InspectionQuota(checked["reason"])
    if checked["status"] != "checked":
        raise RelationError(checked["reason"] or "invalid binomial distance certificate on this lift")
    return {**instance_claim(value), "node": node.id, "evidence": key, "verification_steps": checked["steps"]}
