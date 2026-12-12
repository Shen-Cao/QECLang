"""Representative scoring must follow verified bounds and original physical locality."""
from copy import deepcopy
from dataclasses import asdict, replace
from pathlib import Path

import pytest

from qeclang.analysis import css_distance
from qeclang.constructions import LiftedProduct
from qeclang.constructions.records import load
from qeclang.experiments.cyclic_portfolio import DEFAULT_INSPECTION, CyclicPortfolioLimits
from qeclang.experiments.portfolio_study import score
from qeclang.experiments.study import _candidate


BASE = CyclicPortfolioLimits()


def check(lift, record, historical=BASE, **policy):
    return score.inspect_portfolio_representative(lift, record, historical=historical, **policy)


@pytest.mark.parametrize("a,b,order", [
    ([], [], 3), ([2], [0, 2], 5), ([0, 4, 5], [0, 1, 3, 4], 6),
    ([0, 2, 3, 5], [0, 1], 6), ([1, 3], [0, 4], 6), ([1, 3, 5], [0, 2, 4], 6),
])
def test_small_scores_match_independent_physical_incidence_and_distance(a, b, order):
    lift = _candidate(a, b, order)
    code = lift.lower()
    rows = code.hx.rows + code.hz.rows
    weight = max(row.bit_count() for row in rows)
    degree = max(sum((row >> site) & 1 for row in rows) for site in range(code.n))
    record = score.evaluate_portfolio_representative(lift)
    review = check(lift, record)
    assert review["reader_status"] == "checked" and review["k"] == code.k
    if not code.k:
        assert review["status"] == "no_logicals" and review["objective"] is review["pauli"] is None
        return
    distance = min(css_distance(code, sector, max_weight=3).distance for sector in ("x", "z"))
    assert review["objective"] == record["objective"] == [code.k, distance, -weight, -degree]
    assert record["pauli"]["distance"] == distance and review["status"] == "scored"


def test_giant_source_uses_no_binary_expansion_or_production_on_read(monkeypatch):
    copies = 2**1024
    lift = _candidate([43 + i * copies for i in (0, 13, 14)],
                      [97 + i * copies for i in (0, 1, 3, 4)], 15 * copies)
    program = replace(BASE.program, max_integer_bits=2048, max_group_size=lift.n,
                      max_cyclic_order=lift.n, max_symbolic_sites=lift.n)
    limits = replace(BASE, program=program, execution=replace(BASE.execution, max_axis=0, max_matrix_bits=0))
    artifacts = replace(DEFAULT_INSPECTION.artifacts, max_axis=0, max_matrix_bits=0,
                        max_lift_group_size=lift.n, max_lift_sites=lift.n)

    def forbidden(*args, **kwargs):
        pytest.fail("unexpected search or physical expansion")

    monkeypatch.setattr(LiftedProduct, "lower", forbidden)
    saved = score.evaluate_portfolio_representative(lift, limits=limits)
    monkeypatch.setattr(score, "certify_cyclic_portfolio", forbidden)
    review = check(lift, saved, limits, limits=replace(DEFAULT_INSPECTION, artifacts=artifacts),
                   program_limits=program)
    assert review["objective"] == [4 * copies, 3, -7, -7]
    assert check(lift, saved, limits)["reader_status"] == "budget_exhausted"


def test_execution_prefix_and_reader_refusal_have_different_eligibility():
    lift = _candidate([0, 4, 5], [0, 1, 3, 4], 6)
    limits = replace(BASE, max_probes=0, max_layer_steps=0,
                     execution=replace(BASE.execution, max_axis=0, max_cyclic_transitions=0))
    record = score.evaluate_portfolio_representative(lift, limits=limits)
    assert record["receipt"]["run"]["status"] == "budget_exhausted"
    assert record["pauli"] == dict(lower_bound=1, upper_bound=3, distance=None, status="bounded")
    assert check(lift, record, limits)["objective"] == [4, 1, -7, -7]
    strict = replace(DEFAULT_INSPECTION, max_cyclic_algebra_steps=1)
    refused = check(lift, record, limits, limits=strict)
    assert refused["reader_status"] == "budget_exhausted" and refused["objective"] is None
    assert refused["reader_usage"]["artifact_bytes"] > 0


def test_initial_verification_failure_retains_work_without_accepting_producer_facts():
    lift = _candidate([0, 4, 5], [0, 1, 3, 4], 6)
    limits = replace(BASE, max_probes=0, max_orbit_work=0, max_layer_steps=0,
                     execution=replace(BASE.execution, max_validation_work=0))
    record = score.evaluate_portfolio_representative(lift, limits=limits)
    assert record["status"] == "budget_exhausted" and "inspection" in record["receipt"]["reason"]
    assert record["production_steps"] == sum(r["steps"] for r in record["receipt"]["attempts"]) > 0
    assert record["objective"] is record["k"] is record["pauli"] is record["receipt"]["run"] is None
    assert check(lift, record, limits)["reader_status"] == "checked"


def test_no_budget_and_unsupported_are_unscored_and_bound_to_their_sources():
    lift = _candidate([0, 1], [0, 2], 5)
    limits = replace(BASE, max_steps=0)
    refused = score.evaluate_portfolio_representative(lift, limits=limits)
    assert check(lift, refused, limits)["status"] == "budget_exhausted"
    assert check(lift, refused)["reader_status"] == "invalid_record"
    multi = load(Path(__file__).parents[2] / "examples" / "constructions" / "binomial_rectangle.json")
    other = score.evaluate_portfolio_representative(multi)
    assert check(multi, other)["status"] == "unsupported" and other["objective"] is None
    assert check(multi, refused, limits)["reader_status"] == "invalid_record"


@pytest.mark.parametrize("mutate", [
    lambda r: r.update(production_steps=True),
    lambda r: r["objective"].__setitem__(1, True),
    lambda r: r["objective"].__setitem__(2, False),
    lambda r: r["pauli"].update(distance=True),
    lambda r: r["receipt"]["run"].update(verify_relations=1),
    lambda r: r["receipt"]["run"]["ledger"]["used"].update(cyclic_algebra_steps=True),
    lambda r: r["receipt"]["run"]["ledger"]["limits"].update(max_candidates=0),
    lambda r: r["receipt"]["run"]["trace"][-1]["spent"].update(cyclic_algebra_steps=False),
    lambda r: r["receipt"]["run"]["ledger"]["peak_requested"].update(axis=True),
])
def test_boolean_aliases_and_substituted_ledgers_are_invalid(mutate):
    lift = _candidate([], [], 5)
    row = score.evaluate_portfolio_representative(lift)
    mutate(row)
    review = check(lift, row)
    assert review["reader_status"] == "invalid_record"
    assert review["k"] is review["objective"] is review["pauli"] is None


def test_rebalanced_fake_work_cannot_undercut_verification_or_selected_attempts():
    lift = _candidate([0, 4, 5], [0, 1, 3, 4], 6)
    row = score.evaluate_portfolio_representative(lift)
    fake = deepcopy(row)
    run = fake["receipt"]["run"]
    run["ledger"]["used"]["cyclic_algebra_steps"] = 0
    for step in run["trace"]:
        step["spent"]["cyclic_algebra_steps"] = 0
    assert check(lift, fake)["reader_status"] == "invalid_record"
    fake = deepcopy(row)
    attempt = next(a for a in fake["receipt"]["attempts"] if a["method"] == "low_weight")
    fake["receipt"]["steps"] -= attempt["steps"]
    fake["production_steps"] = fake["receipt"]["steps"]
    attempt["steps"] = 0
    assert check(lift, fake)["reader_status"] == "invalid_record"


def test_policy_consistency_includes_physical_attempts_and_raw_step_ceiling():
    lift = _candidate([0, 41, 47, 49, 62], [0, 3, 13, 20, 42], 63)
    limits = replace(BASE, physical=replace(BASE.physical, regions=1))
    row = score.evaluate_portfolio_representative(lift, limits=limits)
    assert check(lift, row, limits)["objective"] == [28, 8, -10, -10]
    for changed in (replace(limits, max_probes=0), replace(limits, max_steps=row["production_steps"] - 1),
                    replace(limits, physical=replace(limits.physical, regions=0)),
                    replace(limits, physical=replace(limits.physical, max_indices=125)),
                    replace(limits, physical=replace(limits.physical, max_through=5))):
        fake = deepcopy(row)
        fake["receipt"]["limits"] = asdict(changed)
        assert check(lift, fake, changed)["reader_status"] == "invalid_record"
