"""Rebind a checked cyclic proof graph to an identical summand of a new parent."""
from copy import deepcopy
from dataclasses import replace

from qeclang.algebra.polynomial import WorkLimitExceeded
from qeclang.constructions import LiftedProduct
from qeclang.constructions.cyclic_components import (
    ComponentLimits, admit_cyclic_components, validate_component_certificate,
)
from qeclang.workflow import Program
from qeclang.workflow.cyclic_component import component_program
from qeclang.workflow.json_input import validate_json_data
from qeclang.workflow.signatures import identifier
from .bundles import ArchiveLimits, retrieve
from .distance_reuse import _CheckedArchive
from .protocol import EvidenceStoreLimitExceeded, validate_key
from .reuse import _json_policy


_PROOFS = frozenset((
    "lift.import_cyclic_chart", "lift.cyclic_chart_distance", "lift.import_cyclic_low_weight",
    "lift.import_cyclic_distance", "lift.import_cyclic_logical", "lift.cyclic_intersection",
    "lift.import_binomial_distance", "lift.cyclic_from_binomial", "lift.cyclic_elementary",
))
_BRIDGES = frozenset(("lift.cyclic_exclusion", "lift.cyclic_from_css"))
_CSS_PROOFS = frozenset((
    "css.import_exclusion", "css.import_witness", "css.witness_distance",
    "css.combine_distance", "css.full_distance",
))


def _target_policy(target, certificate, limits):
    program, reader = limits.program, limits.inspection
    artifacts = reader.artifacts
    if (target.a.shape != (1, 1) or target.b.shape != (1, 1) or len(target.a.orders) != 1):
        raise ValueError("cyclic reuse requires a scalar cyclic target")
    order, = target.a.orders
    if (order > min(program.max_cyclic_order, program.max_group_size, artifacts.max_lift_group_size)
            or 2 * order > min(program.max_symbolic_sites, artifacts.max_lift_sites)
            or min(program.max_group_factors, artifacts.max_lift_factors,
                   program.max_seed_axis, artifacts.max_lift_seed_axis) < 1
            or min(program.max_seed_entries, artifacts.max_lift_seed_entries) < 2):
        raise EvidenceStoreLimitExceeded("cyclic target exceeds program or reader lift limits")
    policy = ComponentLimits(
        max_integer_bits=min(program.max_integer_bits, reader.record.max_integer_bits,
                             artifacts.max_integer_bits),
        max_terms=min(program.max_seed_terms, reader.max_symbolic_terms,
                      artifacts.max_lift_terms, 2**63 - 1),
        max_steps=min(reader.max_lift_comparison_units, 2**63 - 1),
    )
    try:
        validate_component_certificate(certificate, limits=policy)
    except WorkLimitExceeded as exc:
        raise EvidenceStoreLimitExceeded(str(exc)) from exc
    if order != certificate["parent_order"]:
        raise ValueError("target order differs from the component certificate")
    return policy


def _binding(view, premise, source_id, css_id):
    """Bind one direct CSS expansion while walking backwards from its consumers."""
    if premise.op in _BRIDGES:
        lift, prior, physical, evidence = premise.inputs
        if (lift != source_id or view.node(prior).code_id != source_id
                or css_id not in (None, physical) or view.node(evidence).code_id != physical):
            raise ValueError("cyclic reuse requires a single direct CSS expansion of the child")
        return physical
    if premise.op == "lift.css":
        valid = premise.id == css_id and premise.inputs == (source_id,)
    elif premise.op in _CSS_PROOFS:
        valid = premise.inputs[0] == css_id == premise.code_id
    else:
        valid = premise.op in _PROOFS and premise.inputs[0] == source_id
    if not valid:
        raise ValueError("cyclic reuse requires direct child evidence without search or transport ancestry")
    return css_id


def _select(view, distance_node):
    node = view.node(distance_node)
    if node.result_type != "cyclic_distance_claim" or node.sector != "pauli":
        raise ValueError("expected a completed cyclic distance claim")
    claim = view.claim(node.id, "cyclic_distance")
    if (claim["premise_nodes"] != list(node.inputs)
            or claim["premises"] != [view.digest(ref) for ref in node.inputs]):
        raise ValueError("cyclic claim differs from its checked premises")
    source = view.node(node.code_id)
    if source.op not in ("lift.literal", "lift.cyclic_component"):
        raise ValueError("cyclic reuse requires a literal or component source")
    # Stop at the selected lift. Rebinding its ancestors would introduce the
    # original parent and unrelated claims into the new proof.
    needed = {node.id}
    proofs = []
    css_id = None
    for entry in reversed(view.program.nodes):
        if entry.id not in needed or entry.id == source.id:
            continue
        premise = view.node(entry.id)
        css_id = _binding(view, premise, source.id, css_id)
        proofs.append(premise)
        needed.update(premise.inputs)
    return view.value(source.id, "lift"), claim["source"], reversed(proofs)


def make_cyclic_reuse_program(store, key, distance_node, target, component_certificate, *,
                              limits=ArchiveLimits(), allow_prefix=False) -> Program:
    """Read a checked child claim and reconstruct only its premises on the target.

    Supply a scalar cyclic parent lift and its bare component certificate.
    Physical premises can include one direct binary expansion of the child,
    imported witnesses and exclusions, and their checked interval joins.
    The new program repeats that expansion under its own matrix limits.
    The archive inspection and the new factor check share the reader's relation
    count and lift comparison allowances. The returned program is self-contained
    and verifies the proofs and new relation again when executed or inspected.
    """
    if not isinstance(limits, ArchiveLimits) or type(allow_prefix) is not bool:
        raise TypeError("cyclic reuse requires ArchiveLimits and a boolean prefix policy")
    if not isinstance(target, LiftedProduct):
        raise TypeError("cyclic reuse target must be a LiftedProduct")
    validate_key(key)
    identifier(distance_node, limits.program)
    validate_json_data(component_certificate, limits=_json_policy(limits))
    policy = _target_policy(target, component_certificate, limits)
    certificate = deepcopy(component_certificate)
    received = retrieve(store, key, limits=limits, allow_prefix=allow_prefix)
    view = _CheckedArchive(received, limits)
    review = received["inspection"]
    if review["program"] != view.program.fingerprint():
        raise ValueError("archive inspection identifies a different program")
    source, subject, proofs = _select(view, distance_node)
    if review["reader_usage"]["relation_checks"] >= limits.inspection.max_relation_checks:
        raise EvidenceStoreLimitExceeded("cyclic target exceeds remaining relation checks")
    remaining = limits.inspection.max_lift_comparison_units - review["reader_usage"]["lift_comparison_units"]
    try:
        relation = admit_cyclic_components(
            target, certificate, limits=replace(policy, max_steps=min(policy.max_steps, remaining)))
    except WorkLimitExceeded as exc:
        raise EvidenceStoreLimitExceeded(str(exc)) from exc
    if relation.child != source or relation.child_fingerprint != subject:
        raise ValueError("target component differs from the checked cyclic source")

    data = component_program(target, relation.certificate())
    names = {view.node(distance_node).code_id: "component"}
    for i, proof in enumerate(proofs):
        names[proof.id] = f"proof_{i}"
        data["nodes"].append(dict(id=names[proof.id], op=proof.op, params=proof.params,
                                  inputs=[names[ref] for ref in proof.inputs]))
    data["nodes"].append(dict(id="transport", op="lift.cyclic_transport", params={},
                              inputs=["parent", "component", names[distance_node]]))
    data["outputs"] = ["transport"]
    return Program.from_dict(data, limits=limits.program)


__all__ = ["make_cyclic_reuse_program"]
