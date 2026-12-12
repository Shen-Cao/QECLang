"""Proof-graph and bounded work controls for automatic cyclic assessment."""
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path

import pytest

from qeclang.analysis.branch_support import branch_record_id
from qeclang.analysis.cyclic_quotient import chart, residual
from qeclang.analysis.cyclic_quotient.low_weight import producer as layers
from qeclang.constructions import LiftedProduct
from qeclang.constructions.records import load
from qeclang.experiments.cyclic_portfolio import (
    DEFAULT_INSPECTION, CyclicPortfolioLimits, PhysicalLimits,
    certify_cyclic_portfolio, check_cyclic_portfolio,
)
from qeclang.experiments.cyclic_portfolio import physical, producer
from qeclang.experiments.study import _candidate
from qeclang.workflow import Program, ProgramLimits, replay
from qeclang.workflow.artifacts import describe


EXAMPLES = Path(__file__).parents[2] / "examples" / "constructions"
A2 = load(EXAMPLES / "generalized_bicycle_a2.json")
POLICY = CyclicPortfolioLimits(physical=PhysicalLimits(regions=1))


def _check(lift, limits=POLICY):
    receipt = certify_cyclic_portfolio(lift, limits=limits)
    assert sum(a["steps"] for a in receipt["attempts"]) == receipt["steps"] <= limits.max_steps
    read = check_cyclic_portfolio(lift, json.loads(json.dumps(receipt)))
    if receipt["program"] is None:
        assert read["status"] == "no_evidence" and read["distance"] is None
    else:
        assert read["status"] == "checked" and read["result_status"] == receipt["status"]
        assert all(read[key] == receipt[key] for key in (
            "n", "k", "source", "lower_bound", "upper_bound", "distance", "claim_node",
        ))
    return receipt


def _forbidden(*args, **kwargs):
    pytest.fail("unexpected production or expansion")


@pytest.mark.parametrize("spec,k,d,method", [
    (((), (), 3), 6, 1, "elementary"),
    (((0,), (1, 2), 6), 0, None, "elementary"),
    (((0, 1), (0, 5), 13), 2, 5, "binomial"),
    (((0, 2, 3, 5), (0, 1), 6), 2, 3, "layers"),
])
def test_structural_shortcuts_never_expand(spec, k, d, method, monkeypatch):
    monkeypatch.setattr(LiftedProduct, "lower", _forbidden)
    result = _check(_candidate(*spec))
    assert result["k"] == k and result["distance"] == d
    assert result["claim_node"].startswith(method)


def test_orbit_and_large_order_paths_without_binary_expansion(monkeypatch):
    monkeypatch.setattr(LiftedProduct, "lower", _forbidden)
    short = load(EXAMPLES / "short_span_31.json")
    result = _check(short)
    assert result["claim_node"] == "orbit" and result["distance"] == 5
    assert result["run"]["ledger"]["used"]["cyclic_transitions"] > 0
    order = 2**1024 + 1
    lift = _candidate((0,), (0, 1, 12), order)
    policy = ProgramLimits(max_group_size=order, max_cyclic_order=order,
                           max_integer_bits=2048, max_symbolic_sites=2*order, max_nodes=2)
    limits = replace(POLICY, program=policy, execution=replace(POLICY.execution, max_lift_degree=0))
    row = certify_cyclic_portfolio(lift, limits=limits)
    assert row["status"] == "no_logicals" and row["rank_x"] == order
    reader = replace(DEFAULT_INSPECTION, artifacts=replace(DEFAULT_INSPECTION.artifacts,
                     max_lift_group_size=order, max_lift_sites=2*order))
    assert check_cyclic_portfolio(lift, row, limits=reader, program_limits=policy)["status"] == "checked"


def test_inspection_does_not_run_search_producers_or_lower(monkeypatch):
    row = _check(A2)
    assert row["distance"] == 8 and row["run"]["status"] == "completed"
    assert replay(Program.from_dict(row["program"]), row["run"], limits=POLICY.execution)
    for obj, method in ((producer, "_plan"), (LiftedProduct, "lower"), (chart, "_produce_sector"),
                        (residual, "_extract"), (layers, "representatives"),
                        (physical, "certify_syndrome_branch"), (physical, "find_region_logical")):
        monkeypatch.setattr(obj, method, _forbidden)
    assert check_cyclic_portfolio(A2, row)["distance"] == 8


def test_expansion_is_limited_to_the_component(monkeypatch):
    copies = 23
    left = [1 + i*copies for i in (0, 41, 47, 49, 62)]
    right = [2 + i*copies for i in (0, 3, 13, 20, 42)]
    parent = _candidate(left, right, 63*copies)
    lower = LiftedProduct.lower
    seen = []

    def only_child(lift, *args, **kwargs):
        seen.append(lift.n)
        assert lift.n == 126
        return lower(lift, *args, **kwargs)

    monkeypatch.setattr(LiftedProduct, "lower", only_child)
    row = _check(parent)
    assert row["distance"] == 8 and row["k"] == 28*copies and row["claim_node"] == "excluded_parent"
    assert seen and row["run"]["ledger"]["peak_requested"]["axis"] == 126
    limited = replace(POLICY, execution=replace(POLICY.execution, max_exclusion_verify_steps=128))
    row = _check(parent, limited)
    assert row["status"] == "bounded" and row["claim_node"] == "attained_parent"
    assert (row["lower_bound"], row["upper_bound"]) == (4, 8)


def test_production_verification_and_reader_limits_are_independent():
    row = _check(A2)
    refused = _check(A2, replace(POLICY, max_steps=row["steps"]-1))
    assert refused["status"] == "bounded" and refused["run"]["status"] == "completed"
    assert (refused["lower_bound"], refused["upper_bound"]) == (6, 8)
    spent = row["run"]["ledger"]["used"]["exclusion_verify_steps"]
    partial = _check(A2, replace(POLICY, execution=replace(
        POLICY.execution, max_exclusion_verify_steps=spent - 1)))
    assert partial["status"] == "bounded" and partial["run"]["status"] == "budget_exhausted"
    assert (partial["lower_bound"], partial["upper_bound"]) == (4, 8)
    review = check_cyclic_portfolio(A2, row, limits=replace(DEFAULT_INSPECTION, max_exclusion_verify_steps=0))
    assert review["status"] == "budget_exhausted" and review["lower_bound"] is None
    for steps in (0, 120, 400):
        no_claim = _check(A2, replace(POLICY, max_steps=steps))
        assert no_claim["status"] == "budget_exhausted" and no_claim["k"] is None


@pytest.mark.parametrize("nodes,lo,hi", [(3, 1, 20), (6, 4, 20), (9, 4, 8), (12, 8, 8)])
def test_program_caps_retain_earlier_endpoints(nodes, lo, hi):
    row = _check(A2, replace(POLICY, program=ProgramLimits(max_nodes=nodes)))
    assert (row["lower_bound"], row["upper_bound"]) == (lo, hi)
    assert len(row["program"]["nodes"]) <= nodes
    if lo != hi:
        assert any(item["method"] == "retain" for item in row["attempts"])


def test_foreign_inputs_false_summaries_and_forged_depth():
    result = _check(A2)
    other = _candidate((0, 41, 47, 49, 61), (0, 3, 13, 20, 42), 63)
    assert check_cyclic_portfolio(other, result)["status"] == "invalid_record"
    for key, value in (("n", 125), ("k", True), ("claim_node", "baseline"),
                       ("distance", 9), ("status", "bounded"), ("steps", 0)):
        read = check_cyclic_portfolio(A2, {**result, key: value})
        assert read["status"] == "invalid_record" and read["distance"] is None
    for key in ("physical", "program", "execution"):
        forged = deepcopy(result)
        forged["limits"][key].pop(next(iter(forged["limits"][key])))
        assert check_cyclic_portfolio(A2, forged)["status"] == "invalid_record"
    forged = deepcopy(result)
    node = next(node for node in forged["program"]["nodes"] if node["op"] == "css.import_exclusion")
    record = node["params"]["record"]
    record["through"] = record["claim"]["through"] = 8
    record["record_id"] = branch_record_id(record)
    artifact = describe("exclusion", record)
    step = next(step for step in forged["run"]["trace"] if step["node"] == node["id"])
    old = step["output"]
    del forged["run"]["artifacts"][old]
    forged["run"]["artifacts"][artifact["digest"]] = artifact
    step["output"] = artifact["digest"]
    for stage in forged["run"]["trace"]:
        stage["inputs"] = [artifact["digest"] if key == old else key for key in stage["inputs"]]
    forged["run"]["program"] = Program.from_dict(forged["program"]).fingerprint()
    assert check_cyclic_portfolio(A2, forged)["status"] == "invalid_record"


def test_independent_physical_premises_survive_disabled_imports():
    for cap, lo, hi in (("max_witness_imports", 8, 20), ("max_exclusion_verify_steps", 1, 8)):
        policy = replace(POLICY, execution=replace(POLICY.execution, **{cap: 0}))
        row = _check(A2, policy)
        assert row["run"]["status"] == "completed"
        assert (row["lower_bound"], row["upper_bound"]) == (lo, hi)


def test_skip_expansions_when_bridge_is_unavailable(monkeypatch):
    monkeypatch.setattr(LiftedProduct, "lower", _forbidden)
    for cap in ("max_transports", "max_lift_comparison_units", "max_blocks", "max_symbolic_terms"):
        value = 10 if cap == "max_symbolic_terms" else 0
        policy = replace(POLICY, execution=replace(POLICY.execution, **{cap: value}))
        row = _check(A2, policy)
        assert row["attempts"][-1]["status"] == "skipped"
        assert (row["lower_bound"], row["upper_bound"]) == (4, 20)
        assert _check(_candidate([1], [], 64), policy)["status"] == "no_logicals"
        assert _check(_candidate([], [], 64), policy)["distance"] == 1


def test_smaller_program_reader_limits_are_quota_failures():
    row = _check(A2)
    for key in ("max_nodes", "max_depth", "max_fanout", "max_outputs", "max_edges", "max_inputs",
                "max_id_length", "max_map_entries"):
        review = check_cyclic_portfolio(A2, row, program_limits=ProgramLimits(**{key: 1}))
        assert review["status"] == "budget_exhausted" and review["claim_node"] is None


def test_noncyclic_lift_has_no_portfolio_evidence():
    lift = load(EXAMPLES / "binomial_rectangle.json")
    assert _check(lift)["status"] == "unsupported"
