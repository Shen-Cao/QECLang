"""Elementary distance rules for unit and empty scalar cyclic seeds."""
from dataclasses import replace
from pathlib import Path

import pytest

from qeclang.analysis.cyclic_quotient import chart
from qeclang.constructions import LiftedProduct
from qeclang.constructions.records import fingerprint, load, to_dict
from qeclang.experiments.study import _candidate
from qeclang.workflow import (
    CyclicExecutionLimits, CyclicInspectionLimits, Program, ProgramLimits, execute, inspect_run,
)
from qeclang.workflow.artifacts import describe
from qeclang.workflow.cyclic import operations
from qeclang.workflow.import_artifact import ImportLimits


def _program(lift, *, limits=ProgramLimits(), repeat=False, **params):
    nodes = [dict(id="lift", op="lift.literal", inputs=[], params={"construction": to_dict(lift)}),
             dict(id="rule", op="lift.cyclic_elementary", inputs=["lift"], params=params)]
    if repeat:
        nodes.append({**nodes[-1], "id": "again"})
    return Program.from_dict(dict(schema="qeclang.program.v1", nodes=nodes,
                                  outputs=["rule"]), limits=limits)


@pytest.mark.parametrize("a,b", [([], []), ([4], []), ([], [3]), ([2], [1, 3, 6]),
                                 ([1, 2, 4], [5]), ([4], [6])])
def test_empty_and_monomial_sources_match_physical_ranks(a, b):
    lift = _candidate(a, b, 7)
    native = lift.lower()
    p = _program(lift)
    run = execute(p, verify_relations=False)
    result = inspect_run(p, run)
    fact, = result["claims"]
    assert result["status"] == "checked" and fact["source"] == fingerprint(lift)
    assert (fact["rank_x"], fact["rank_z"], fact["k"]) == (native.hx.rank(), native.hz.rank(), native.k)
    empty = not a and not b
    assert fact["status"] == ("exact" if empty else "no_logicals")
    for key in ("lower_bound", "upper_bound", "distance"):
        assert fact[key] == (1 if empty else None)
    assert result["reader_usage"]["certificates"] == 0
    assert result["reader_usage"]["cyclic_algebra_steps"] == 1 + len(a) + len(b)


def test_giant_monomial_needs_neither_chart_nor_lowering(monkeypatch):
    order = 2**1024 + 1
    lift = _candidate([order - 1], [0, 5, order - 2], order)
    limits = ProgramLimits(max_cyclic_order=order, max_group_size=order, max_symbolic_sites=2*order,
                           max_integer_bits=2048)
    p = _program(lift, limits=limits)

    def forbid(*args, **kwargs):
        pytest.fail("elementary proof attempted polynomial or binary work")

    for name in ("lower", "symbolic_checks", "sparse_checks"):
        monkeypatch.setattr(LiftedProduct, name, forbid)
    monkeypatch.setattr(chart, "admit_chart", forbid)
    execution = CyclicExecutionLimits(max_lift_degree=0, max_axis=0, max_matrix_bits=0,
                                      max_symbolic_terms=4, max_cyclic_algebra_steps=5)
    imports = ImportLimits(max_axis=0, max_matrix_bits=0, max_lift_sites=2*order,
                           max_lift_group_size=order, max_lift_terms=4)
    reader = CyclicInspectionLimits(max_lift_degree=0, max_certificates=0,
                                    max_cyclic_algebra_steps=5, artifacts=imports)
    run = execute(p, limits=execution)
    assert run["status"] == "completed" and run["ledger"]["used"]["cyclic_algebra_steps"] == 5
    result = inspect_run(p, run, limits=reader)
    fact, = result["claims"]
    assert fact["rank_x"] == fact["rank_z"] == order and fact["k"] == 0
    assert fact["status"] == "no_logicals"
    for short in (replace(reader, max_symbolic_terms=3),
                  replace(reader, artifacts=replace(imports, max_lift_terms=3))):
        assert inspect_run(p, run, limits=short)["status"] == "budget_exhausted"


def test_elementary_work_charged_before_source_hash_and_again_per_node(monkeypatch):
    p = _program(_candidate([0, 1], [2], 5), repeat=True)
    full = execute(p)
    assert full["ledger"]["used"]["cyclic_algebra_steps"] == 8
    tight = CyclicExecutionLimits(max_cyclic_algebra_steps=7)
    short = execute(p, limits=tight, verify_relations=False)
    assert short["status"] == "budget_exhausted" and short["trace"][-1]["node"] == "again"
    prefix = inspect_run(p, short, allow_prefix=True)
    assert prefix["status"] == "checked_prefix" and prefix["claims"][-1]["node"] == "rule"
    strict = CyclicInspectionLimits(max_cyclic_algebra_steps=7)
    assert inspect_run(p, full, limits=strict)["status"] == "budget_exhausted"

    def forbid(*args):
        pytest.fail("source hashing exceeded admission budgets")

    monkeypatch.setattr(operations, "fingerprint", forbid)
    for caps in (dict(max_cyclic_algebra_steps=3), dict(max_symbolic_terms=2)):
        assert execute(p, limits=CyclicExecutionLimits(**caps))["status"] == "budget_exhausted"
        assert inspect_run(p, full, limits=CyclicInspectionLimits(**caps))["status"] == "budget_exhausted"


def test_unsupported_seeds_cannot_claim_a_checked_rule():
    for a, b in (([], [0, 1]), ([0, 1], []), ([1, 2], [2, 3])):
        p = _program(_candidate(a, b, 5))
        failed = execute(p, verify_relations=False)
        assert failed["status"] == "verification_failed" and not failed["outputs"]
        assert failed["ledger"]["used"]["cyclic_algebra_steps"] == 1 + len(a) + len(b)
    with pytest.raises(ValueError):
        _program(_candidate([], [], 3), certificate={})
    rectangle = Path(__file__).resolve().parents[2] / "examples" / "constructions" / "binomial_rectangle.json"
    with pytest.raises(ValueError, match="one cyclic factor"):
        _program(load(rectangle))


def test_rehashed_false_empty_seed_claim_is_rejected():
    p = _program(_candidate([], [], 3))
    run = execute(p)
    original = run["artifacts"].pop(run["outputs"]["rule"])["payload"]
    false = describe("cyclic_distance_claim", {**original, "lower_bound": 2, "upper_bound": 2, "distance": 2})
    run["artifacts"][false["digest"]] = false
    run["outputs"]["rule"] = run["trace"][-1]["output"] = false["digest"]
    review = inspect_run(p, run)
    assert review["status"] == "invalid_record" and not review["claims"]
