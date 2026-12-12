"""Check a scalar cyclic direct-sum certificate before exposing its component lift."""
from qeclang.algebra.polynomial import ArithmeticBudget, WorkLimitExceeded
from qeclang.constructions.records import to_dict
from .budget import BudgetExceeded
from .json_input import JSONLimitExceeded
from .lift_inspection import InspectionQuota
from .relations import RelationError


def component_program(lift, certificate):
    """Build a data-only program that checks the certificate and returns the component."""
    return {"schema": "qeclang.program.v1", "nodes": [
        {"id": "parent", "op": "lift.literal", "inputs": [], "params": {"construction": to_dict(lift)}},
        {"id": "component", "op": "lift.cyclic_component", "inputs": ["parent"],
         "params": {"certificate": certificate}},
    ], "outputs": ["component"]}


def static_shape(record, parent, limits):
    from qeclang.constructions.cyclic_components import ComponentLimits, validate_component_certificate
    policy = ComponentLimits(max_integer_bits=limits.max_integer_bits, max_terms=min(limits.max_seed_terms, 2**63-1))
    try:
        validate_component_certificate(record, limits=policy)
    except WorkLimitExceeded as error:
        raise JSONLimitExceeded(str(error)) from error
    size, copies = record["child_order"], record["copies"]
    if (2*record["parent_order"] != parent.n or record["parent_order"] != parent.mx
            or parent.mx != parent.mz or size*copies != record["parent_order"]):
        raise ValueError("cyclic component certificate differs from the input shape")
    if (limits.max_group_factors < 1 or limits.max_seed_axis < 1 or limits.max_seed_entries < 2
            or size > min(limits.max_cyclic_order, limits.max_group_size) or 2*size > limits.max_symbolic_sites):
        raise JSONLimitExceeded("cyclic component exceeds program symbolic admission")
    return 2*size, size, size


class _ComponentLimit(BudgetExceeded):
    def __init__(self, reason):
        self.detail = {"resource": "cyclic_component_verification"}
        Exception.__init__(self, reason)


def _check(lift, record, budget, bits, terms):
    from qeclang.constructions.cyclic_components import ComponentLimits, admit_cyclic_components
    policy = ComponentLimits(max_integer_bits=bits, max_terms=min(terms, 2**63-1), max_steps=budget.max_steps)
    return admit_cyclic_components(lift, record, limits=policy, budget=budget)


def component_binding(node, record):
    """Retain just the checked edge identities and multiplicity for later transport."""
    return node.inputs[0], record["source"], record["child"], record["copies"]


def execute_component(lift, record, ledger, program_limits):
    budget = ArithmeticBudget(min(ledger.remaining("lift_comparison_units"), 2**63-1))
    try:
        relation = _check(lift, record, budget, program_limits.max_integer_bits,
                          min(program_limits.max_seed_terms, ledger.limits.max_symbolic_terms))
        return relation.child
    except WorkLimitExceeded as exc:
        raise _ComponentLimit(str(exc)) from exc
    except ValueError as exc:
        raise RelationError(str(exc)) from exc
    finally:
        ledger.charge("lift_comparison_units", budget.used)


def inspect_component(node, parent, child, source_key, target_key, reader):
    budget = ArithmeticBudget(min(reader.lifts.remaining_comparison_units, 2**63-1))
    policy = reader.limits
    record = node.params["certificate"]
    try:
        relation = _check(parent, record, budget, min(policy.record.max_integer_bits, policy.artifacts.max_integer_bits),
                          min(policy.max_symbolic_terms, policy.artifacts.max_lift_terms))
        if child != relation.child:
            raise RelationError("returned lift differs from the independently reconstructed component")
    except WorkLimitExceeded as exc:
        raise InspectionQuota(str(exc)) from exc
    finally:
        reader.lifts.remaining_comparison_units -= budget.used
    reader.components[node.id] = component_binding(node, record)
    return {"node": node.id, "operation": node.op, "source": source_key, "target": target_key,
            "parent_construction": record["source"], "component_construction": record["child"],
            "copies": record["copies"], "verification_steps": budget.used,
            "guarantees": ["direct_sum_of_identical_components", "indexed_check_and_qubit_embeddings",
                           "additive_check_ranks_and_logical_dimension", "equal_finite_sector_distances"]}
