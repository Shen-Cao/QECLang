"""Refusals, foreign child proofs and direct-sum binding controls."""
from copy import deepcopy
from dataclasses import replace

from benchmark_binomial_distance import require
from cyclic_components.cases import LIMITS
from qeclang.analysis.component_distance import certify_component_distance, check_component_distance, transport_component_distance
from qeclang.constructions.cyclic_components import check_cyclic_components, factor_cyclic_components
from qeclang.constructions.records import fingerprint
from qeclang.experiments.study import _candidate


def controls():
    parent = _candidate((1, 53, 57), (2, 6, 14, 18), 60)
    factor = factor_cyclic_components(parent)["certificate"]
    valid = certify_component_distance(parent, limits=LIMITS)
    foreign = certify_component_distance(_candidate((0, 1), (0, 5), 13), limits=LIMITS)
    for name, key, value in (
        ("changed_a_origin", "origin_a", 2), ("changed_b_origin", "origin_b", 3),
        ("changed_copies", "copies", 2), ("changed_child_support", "b_support", [0, 1, 2, 4]),
        ("changed_child_digest", "child", "0"*64),
    ):
        checked = check_cyclic_components(parent, {**factor, key: value})
        yield {"kind": "control", "case": name, "result": checked,
               "status": "checked" if checked["status"] == "invalid_record" and checked["copies"] is None else "error"}
    left, right = [2*v for v in factor["a_support"]], [2*v for v in factor["b_support"]]
    coarser = {**factor, "copies": 2, "child_order": 30, "a_support": left,
               "b_support": right, "child": fingerprint(_candidate(left, right, 30))}
    checked = check_cyclic_components(parent, coarser)
    yield {"kind": "control", "case": "valid_nonmaximal_split", "result": checked,
           "status": "checked" if checked["status"] == "invalid_record" and checked["copies"] is None else "error"}
    for name, key in (("forged_parent_dimension", "k"), ("forged_parent_upper", "upper_bound")):
        bad = {**valid, key: valid[key]+1}
        review = check_component_distance(parent, bad)
        yield {"kind": "control", "case": name, "result": review,
               "status": "checked" if review["status"] == "invalid_record" else "error"}
    foreign_check = transport_component_distance(parent, factor, foreign["child_evidence"], limits=LIMITS)
    yield {"kind": "control", "case": "foreign_archived_child", "result": foreign_check,
           "status": "checked" if foreign_check["status"] == "invalid_record" and foreign_check["distance"] is None else "error"}
    mismatched = deepcopy(valid)
    mismatched["child_evidence"] = foreign["child_evidence"]
    changed = check_component_distance(parent, mismatched)
    yield {"kind": "control", "case": "swapped_composed_proof", "result": changed,
           "status": "checked" if changed["status"] == "invalid_record" else "error"}

    refused = certify_component_distance(parent, limits=replace(LIMITS, factor=replace(LIMITS.factor, max_steps=0)))
    yield {"kind": "control", "case": "no_factor_budget", "result": refused,
           "status": "checked" if refused["status"] == "budget_exhausted" and refused["distance"] is None else "error"}
    small_order = replace(LIMITS.orbit.trellis.quotient, max_order=14)
    limited = replace(LIMITS, orbit=replace(LIMITS.orbit, trellis=replace(LIMITS.orbit.trellis, quotient=small_order)))
    # A translated one-copy parent still has child order 15.
    one = _candidate((1, 13, 14), (2, 3, 5, 6), 15)
    stopped = certify_component_distance(one, backend="orbit", limits=limited)
    yield {"kind": "control", "case": "one_copy_child_order_refusal", "result": stopped,
           "status": "checked" if stopped["copies"] == 1 and stopped["k"] is None and
           stopped["lower_bound"] is None and stopped["evidence"] == "factor_only" else "error"}
    tight = replace(LIMITS, orbit=replace(LIMITS.orbit, max_transitions=0))
    review = check_component_distance(parent, valid, limits=tight)
    yield {"kind": "control", "case": "late_child_reader_refusal", "result": review,
           "status": "checked" if review["status"] == "budget_exhausted" and review["k"] == 16
           and (review["lower_bound"], review["upper_bound"], review["distance"]) == (2, 3, None) else "error"}
    for name, a, b, expected_k, distance in (
        ("unit_child", (1,), (2, 6, 14), 0, None), ("free_child", (), (), 120, 1),
    ):
        code = _candidate(a, b, 60)
        row = certify_component_distance(code, limits=LIMITS)
        checked = check_component_distance(code, row, limits=LIMITS)
        require(checked["status"] == "checked", "analytic child refused independent inspection")
        yield {"kind": "control", "case": name, "result": row,
               "status": "checked" if checked["k"] == expected_k and checked["distance"] == distance else "error"}
