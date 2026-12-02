from copy import deepcopy
from dataclasses import replace

import pytest

from qeclang.algebra import BinaryMatrix
from qeclang.algebra.polynomial import ArithmeticBudget
from qeclang.analysis.cyclic_quotient import certify_cyclic_quotient
from qeclang.analysis.cyclic_quotient.distance import CyclicDistanceLimits, certify_cyclic_distance, producer
from qeclang.analysis.cyclic_quotient.distance import check as checker
from qeclang.analysis.cyclic_quotient.distance import evidence
from qeclang.analysis.cyclic_quotient.trellis import forward, minimize_cyclic_coset
from qeclang.constructions import LiftedProduct
from qeclang.constructions.records import canonical_json
from qeclang.experiments.study import _candidate


def case(order=7, a=(0, 4, 6), b=(0, 2, 3, 4), limits=CyclicDistanceLimits()):
    lift = _candidate(a, b, order)
    chart = certify_cyclic_quotient(lift)["certificate"]
    return lift, certify_cyclic_distance(lift, chart, limits=limits)


def rehash_rows(receipt):
    receipt["usage"]["record_bytes"] = sum(len(canonical_json(row)) for row in receipt["orbits"])
    return receipt


def test_one_chart_all_orbits_and_independent_reciprocal_sector_proof(monkeypatch):
    lift, row = case()
    assert row["chart_certificate"]["sectors"]["z"]["g"] != row["chart_certificate"]["sectors"]["x"]["g"]
    calls = []
    original = evidence.admit_chart

    def once(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)

    def trap(*args, **kwargs):
        pytest.fail("reader invoked an orbit producer, forward optimizer or physical expansion")

    monkeypatch.setattr(evidence, "admit_chart", once)
    monkeypatch.setattr(producer._Cover, "run", trap)
    monkeypatch.setattr(forward, "solve", trap)
    monkeypatch.setattr(LiftedProduct, "lower", trap)
    monkeypatch.setattr(BinaryMatrix, "rank", trap)
    checked = checker.check_cyclic_distance(lift, row)
    assert checked["status"] == "checked" and checked["exact"] and checked["coverage_complete"]
    assert checked["d_x"] == checked["d_z"] == checked["distance"] == 3
    assert checked["k"] == 6 and checked["covered_labels"] == 63 and checked["verified_orbits"] == 9
    assert calls == [1] and checked["usage"]["orbit_steps"] == 63
    assert checked["usage"]["peak_traceback_entries"] == 0
    monkeypatch.setattr(checker, "star", lambda word, order, budget: 0)
    bad = checker.check_cyclic_distance(lift, row)
    assert bad["status"] == "invalid_record" and not bad["attainable"]
    assert "swap" in bad["reason"]


def test_independent_budgets_are_cumulative_and_never_promote_coverage():
    lift, row = case()
    full = checker.check_cyclic_distance(lift, row)
    used = full["usage"]
    limits = CyclicDistanceLimits(max_candidates=used["candidates"], max_orbit_steps=used["orbit_steps"],
                                  max_orbits=full["verified_orbits"], max_algebra_steps=used["algebra_steps"],
                                  max_state_visits=used["state_visits"], max_transitions=used["transitions"],
                                  max_record_bytes=used["record_bytes"])
    assert checker.check_cyclic_distance(lift, row, limits=limits)["exact"]
    for name in ("max_candidates", "max_orbit_steps", "max_orbits", "max_algebra_steps", "max_state_visits",
                 "max_transitions", "max_record_bytes"):
        tight = replace(limits, **{name: getattr(limits, name)-1})
        result = checker.check_cyclic_distance(lift, row, limits=tight)
        assert result["status"] == "budget_exhausted" and result["attainable"]
        assert result["lower_bound"] == 1 and result["upper_bound"] == 3
        assert result["distance"] is None and not result["exact"] and not result["coverage_complete"]
    no_chart = checker.check_cyclic_distance(lift, row, limits=replace(limits, max_algebra_steps=0))
    assert no_chart["status"] == "budget_exhausted" and not no_chart["attainable"]
    assert no_chart["upper_bound"] is no_chart["lower_bound"] is None


def test_no_logicals_and_immediate_weight_one_require_no_coverage_allocation(monkeypatch):
    limits = CyclicDistanceLimits(max_orbits=0, max_candidates=0, max_orbit_steps=0, max_record_bytes=0,
                                  max_transitions=0, max_state_visits=0)
    monkeypatch.setattr(LiftedProduct, "lower", lambda *args, **kwargs: pytest.fail("physical expansion"))
    trivial, no_log = case(4096, (0,), (), limits)
    cleared = checker.check_cyclic_distance(trivial, no_log, limits=limits)
    assert cleared["status"] == "checked" and cleared["no_logicals"] and cleared["k"] == 0
    assert cleared["distance"] is cleared["lower_bound"] is cleared["upper_bound"] is None
    assert cleared["coverage_complete"] and not cleared["attainable"]
    huge, one = case(4096, (), (), limits)
    early = checker.check_cyclic_distance(huge, one, limits=limits)
    assert early["status"] == "checked" and early["exact"] and not early["no_logicals"]
    assert early["distance"] == 1 and early["k"] == 8192 and early["verified_orbits"] == 0
    assert not early["coverage_complete"]
    wrong = dict(one, coverage_complete=True)
    assert checker.check_cyclic_distance(huge, wrong, limits=limits)["status"] == "invalid_record"
    bogus = dict(no_log, upper_bound=1, lower_bound=1)
    assert checker.check_cyclic_distance(trivial, bogus, limits=limits)["status"] == "invalid_record"


def test_upper_can_come_from_unretained_class_and_full_coverage_can_remain_bounded():
    limit = CyclicDistanceLimits()
    args = 6, (0, 4, 5), (0, 1, 3, 4)
    lift, discarded = case(*args, limits=replace(limit, max_record_bytes=1))
    assert not discarded["orbits"] and discarded["upper_bound"] == 2
    checked = checker.check_cyclic_distance(lift, discarded)
    assert checked["status"] == "checked" and checked["attainable"] and not checked["coverage_complete"]
    assert checked["lower_bound"] == 1 and checked["upper_bound"] == 2 and not checked["exact"]
    item = evidence.admit_distance_winner(lift, discarded, limit, ArithmeticBudget())
    assert sum(v.bit_count() for v in item.operator) == item.weight == 2
    forged = dict(discarded, status="exact", reason=None, lower_bound=2)
    assert checker.check_cyclic_distance(lift, forged)["status"] == "invalid_record"
    # Upper export does not need, and cannot establish, that false code-wide lower bound.
    assert evidence.admit_distance_winner(lift, forged, limit, ArithmeticBudget()).weight == 2
    lift, unresolved = case(*args, limits=replace(limit, max_transitions=0))
    checked = checker.check_cyclic_distance(lift, unresolved)
    assert checked["status"] == "checked" and checked["coverage_complete"] and not checked["exact"]
    assert checked["lower_bound"] == 1 and checked["distance"] is None


def test_first_returns_disjoint_classes_source_and_inner_bounds_survive_reencoding():
    lift, full = case(6, (0, 4, 5), (0, 1, 3, 4))
    altered = []
    for key, value in (("covered_labels", full["covered_labels"]-1), ("coverage_complete", False),
                       ("source", "0"*64), ("k", True), ("lower_bound", 3)):
        altered.append(dict(full, **{key: value}))
    for field, update in (("period", 6), ("period", 1), ("coordinates", ["0x0", "0x0"])):
        wrong = deepcopy(full)
        wrong["orbits"][0][field] = update
        altered.append(rehash_rows(wrong))
    duplicate = deepcopy(full)
    duplicate["orbits"][1] = deepcopy(duplicate["orbits"][0])
    altered.append(rehash_rows(duplicate))
    minimum = deepcopy(full)
    equivalent = ["0x2", "0x0"]
    leaf = minimize_cyclic_coset(lift, full["chart_certificate"], sector="z", coordinates=equivalent)
    minimum["orbits"][0] = dict(period=3, coordinates=equivalent,
                                coset={k: v for k, v in leaf.items() if k != "chart_certificate"})
    altered.append(rehash_rows(minimum))
    bad_leaf = deepcopy(full)
    bad_leaf["orbits"][0]["coset"]["geometry"]["offsets"][0] += 1
    altered.append(rehash_rows(bad_leaf))
    winner = deepcopy(full)
    winner["winner"]["coordinates"] = ["0x0", "0x0"]
    altered.append(winner)
    for invalid in altered:
        checked = checker.check_cyclic_distance(lift, invalid)
        assert checked["status"] == "invalid_record" and checked["distance"] is None


def test_no_evidence_and_bounded_large_input_admission():
    limits = CyclicDistanceLimits()
    lift, full = case()
    none = certify_cyclic_distance(lift, full["chart_certificate"], limits=replace(limits, max_algebra_steps=0))
    assert checker.check_cyclic_distance(lift, none)["status"] == "no_evidence"
    assert checker.check_cyclic_distance(lift, dict(none, covered_labels=1))["status"] == "invalid_record"
    oversized = deepcopy(full)
    oversized["orbits"][0]["coset"]["reason"] = "x"*10_000
    stopped = checker.check_cyclic_distance(lift, oversized, limits=replace(limits, max_record_bytes=256))
    assert stopped["status"] == "budget_exhausted" and stopped["attainable"] and stopped["verified_orbits"] == 0
