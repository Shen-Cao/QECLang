from copy import deepcopy
from dataclasses import replace
from itertools import product

import pytest

from qeclang.algebra import BinaryMatrix
from qeclang.algebra.binary import set_bits
from qeclang.algebra.polynomial import ArithmeticBudget, WorkLimitExceeded
from qeclang.analysis.cyclic_quotient import certify_cyclic_quotient
from qeclang.analysis.cyclic_quotient.trellis import CosetTrellisLimits, forward, minimize_cyclic_coset
from qeclang.analysis.cyclic_quotient.trellis.backward import ReverseLayout, backward_minimum
from qeclang.analysis.cyclic_quotient.trellis.check import check_cyclic_coset_minimum
from qeclang.analysis.cyclic_quotient.trellis.evidence import admit_attainment
from qeclang.constructions import LiftedProduct
from qeclang.experiments.study import _candidate


def _receipt(lift, coords=("0x1", "0x0"), sector="z", limits=CosetTrellisLimits()):
    cert = certify_cyclic_quotient(lift)["certificate"]
    return minimize_cyclic_coset(lift, cert, sector=sector, coordinates=list(coords), limits=limits)


def _usage():
    return dict(transitions=0, state_visits=0, starts_completed=0)


def test_backward_suffix_recurrence_for_zero_width_empty_tap_and_forced_high_inputs():
    # Both choices are parallel branches into state zero; only the first two
    # physical multiplier bits may vary. Their output positions are rotated.
    zero = ReverseLayout(5, (2, 0), (0, 0), ((0,), ()), (0b11111, 0b10001), 2)
    used = _usage()
    assert backward_minimum(zero, CosetTrellisLimits(), used) == 5
    assert used["starts_completed"] == 1 and used["transitions"] == 7
    # Delay two wraps across the left boundary. Test every possible free suffix
    # length against literal convolution on the original site labels.
    for data_bits in range(6):
        plan = ReverseLayout(5, (4, 1), (2, 0), ((0, 2), (0,)), (0b10111, 0b01001), data_bits)
        costs = []
        for rho in range(1 << data_bits):
            total = 0
            for j in range(5):
                for block in (0, 1):
                    bit = (plan.reference[block] >> j) & 1
                    for delay in plan.delays[block]:
                        bit ^= (rho >> ((j-plan.origins[block]-delay) % 5)) & 1
                    total += bit
            costs.append(total)
        used = _usage()
        assert backward_minimum(plan, CosetTrellisLimits(), used) == min(costs)
        assert used["starts_completed"] == 1 << max(0, 2-(5-data_bits))


def test_independent_reader_accepts_multiple_canonical_attaining_boundaries(monkeypatch):
    lift = _candidate([0, 1, 2, 3], [5, 6, 0, 1], 7)
    rows = lift.lower().hz.rows
    original = _receipt(lift)
    assert original["geometry"]["offsets"] == [5, 4]
    item = admit_attainment(lift, original, CosetTrellisLimits(), ArithmeticBudget())
    canonical = item.reference[0] | (item.reference[1] << lift.a.group_size)
    minima = []
    for rho in range(1 << original["geometry"]["input_bits"]):
        word = canonical
        for row in set_bits(rho):
            word ^= rows[row]
        if word.bit_count() == original["upper_bound"]:
            minima.append(rho)
    assert len(minima) > 1

    def forbidden(*args, **kwargs):
        pytest.fail("independent check invoked forward search, traceback, expansion or rank")

    for name in ("solve", "_fixed_start", "_recover"):
        monkeypatch.setattr(forward, name, forbidden)
    monkeypatch.setattr(LiftedProduct, "lower", forbidden)
    monkeypatch.setattr(BinaryMatrix, "rank", forbidden)
    limits = CosetTrellisLimits(max_traceback_entries=0)
    for rho in minima:
        same = dict(original, boundary_multiplier=hex(rho))
        review = check_cyclic_coset_minimum(lift, same, limits=limits)
        assert review["status"] == "checked" and review["attainable"] and review["exact"]
        assert review["minimum"] == 2 and review["usage"]["traceback_entries"] == 0
        assert review["usage"]["starts_completed"] == 4


def test_rehashed_label_rotation_and_equivalent_noncanonical_multiplier_rejected():
    lift = _candidate([0, 1, 2, 3], [6, 8, 0, 1], 9)
    row = _receipt(lift, sector="x")
    item = admit_attainment(lift, row, CosetTrellisLimits(), ArithmeticBudget())
    noncanonical = hex(item.rho ^ item.entry.F)
    wrong_weight = sum(word.bit_count() for word in item.reference)
    assert wrong_weight > row["upper_bound"]
    false_exact = dict(row, lower_bound=wrong_weight, upper_bound=wrong_weight, boundary_multiplier="0x0")
    # An attainable weight on the correct class is insufficient for an exact minimum.
    assert admit_attainment(lift, false_exact, CosetTrellisLimits(), ArithmeticBudget()).weight == wrong_weight
    wrong_geometry = []
    for field, change in (("offsets", [1, 8]), ("spans", [3, True]), ("memory", 5), ("input_bits", 9)):
        wrong_geometry.append(dict(row, geometry={**row["geometry"], field: change}))
    bad = [false_exact, dict(row, source="0"*64), dict(row, boundary_multiplier=noncanonical),
           dict(row, upper_bound=True), dict(row, coordinates=["0x0", "0x0"]),
           dict(row, geometry=None), dict(row, sector="wrong"), *wrong_geometry]
    for altered in bad:
        review = check_cyclic_coset_minimum(lift, altered)
        assert review["status"] == "invalid_record" and review["minimum"] is None
        assert not review["exact"] and not review["attainable"]


def test_reader_caps_preserve_only_independently_attained_bounds_and_spend():
    lift = _candidate([0, 1, 2, 3], [6, 8, 0, 1], 9)
    result = _receipt(lift, sector="x")
    full = check_cyclic_coset_minimum(lift, result)
    g = result["geometry"]
    states = 1 << g["memory"]
    policy = CosetTrellisLimits(max_span=g["memory"], max_states=states, max_metric_entries=2*states,
                                max_transitions=full["usage"]["transitions"],
                                max_state_visits=full["usage"]["state_visits"], max_traceback_entries=0)
    ok = check_cyclic_coset_minimum(lift, result, limits=policy)
    assert ok["status"] == "checked" and ok["exact"]
    for key in ("max_span", "max_states", "max_metric_entries", "max_transitions", "max_state_visits"):
        limited = replace(policy, **{key: getattr(policy, key)-1})
        denied = check_cyclic_coset_minimum(lift, result, limits=limited)
        assert denied["status"] == "budget_exhausted" and denied["attainable"] and not denied["exact"]
        assert denied["lower_bound"] == 1 and denied["upper_bound"] == ok["minimum"] and denied["minimum"] is None
    witness_budget = ArithmeticBudget()
    admit_attainment(lift, result, policy, witness_budget)
    for steps, attained in ((witness_budget.used-1, False), (witness_budget.used, True)):
        algebra = replace(policy.quotient, max_steps=steps)
        denied = check_cyclic_coset_minimum(lift, result, limits=replace(policy, quotient=algebra))
        assert denied["status"] == "budget_exhausted" and denied["attainable"] is attained
        assert (denied["upper_bound"] == result["upper_bound"]) is attained


def test_refusal_prefix_never_proves_an_optimum_and_singleton_needs_no_dp(monkeypatch):
    lift = _candidate([0, 1, 2, 3], [6, 8, 0, 1], 9)
    bounded = _receipt(lift, sector="x", limits=CosetTrellisLimits(max_traceback_entries=0))
    assert bounded["status"] == "bounded" and bounded["usage"]["starts_completed"] > 0
    shallow = CosetTrellisLimits(max_span=0, max_states=0, max_metric_entries=0,
                                 max_transitions=0, max_state_visits=0, max_traceback_entries=0)
    verified = check_cyclic_coset_minimum(lift, bounded, limits=shallow)
    assert verified["status"] == "checked" and not verified["exact"] and verified["attainable"]
    assert verified["lower_bound"] == 1 and verified["minimum"] is None
    assert check_cyclic_coset_minimum(lift, dict(bounded, lower_bound=2))["status"] == "invalid_record"
    from qeclang.analysis.cyclic_quotient.trellis import check
    monkeypatch.setattr(check, "backward_minimum", lambda *a: pytest.fail("unnecessary trellis"))
    free = _candidate([], [], 9)
    for a, b in product((0, 7), (0, 12)):
        result = _receipt(free, coords=(hex(a), hex(b)), limits=shallow)
        claim = check_cyclic_coset_minimum(free, result, limits=shallow)
        assert claim["minimum"] == a.bit_count()+b.bit_count()
        assert claim["exact"] and claim["usage"]["starts_completed"] == 0
    exhausted = _receipt(lift, limits=replace(shallow, quotient=replace(shallow.quotient, max_steps=0)))
    assert check_cyclic_coset_minimum(lift, exhausted)["status"] == "no_evidence"
    fake = deepcopy(exhausted)
    fake["lower_bound"] = 0
    assert check_cyclic_coset_minimum(lift, fake)["status"] == "invalid_record"


def test_order_of_guard_checks_prevents_exponential_allocation():
    plan = ReverseLayout(10**12, (0, 0), (10**10, 0), ((10**10,), ()), (0, 0), 1)
    with pytest.raises(WorkLimitExceeded, match="max_states"):
        backward_minimum(plan, CosetTrellisLimits(max_span=10**12), _usage())
