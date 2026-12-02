from dataclasses import replace
from itertools import product

import pytest

from qeclang.algebra.polynomial import ArithmeticBudget, WorkLimitExceeded
from qeclang.analysis.cyclic_quotient import certify_cyclic_quotient, synthesize_cyclic_logical
from qeclang.analysis.cyclic_quotient.trellis import CosetTrellisLimits, minimize_cyclic_coset
from qeclang.analysis.cyclic_quotient.trellis import forward
from qeclang.analysis.cyclic_quotient.trellis.geometry import Layout, _arc, admit_coset, plan_layout, state_count
from qeclang.constructions import LiftedProduct
from qeclang.experiments.study import _candidate


def positions(word):
    return [i for i in range(word.bit_length()) if word >> i & 1]


def case(order):
    # The raw first support is inverted by the Z-sector physical syndrome.
    lift = _candidate([0,order-1,order-2,order-3], [0,1,2,4], order)
    return lift, certify_cyclic_quotient(lift)["certificate"]


def forbidden(*args, **kwargs):
    raise AssertionError("search unexpectedly allocated physical or dynamic-programming work")


def test_small_cosets_are_exhaustive_on_the_original_unrotated_rows():
    for order in range(1,5):
        for a,b in product(range(1 << order),repeat=2):
            lift = _candidate(positions(a),positions(b),order)
            code = lift.lower()
            chart = certify_cyclic_quotient(lift)["certificate"]
            for sector, rows in (("x",code.hx.rows),("z",code.hz.rows)):
                span = {0}
                for row in rows:
                    span |= {v^row for v in span}
                dim = int(chart["sectors"][sector]["g"],16).bit_length()-1
                for left,right in product(range(1<<dim),repeat=2):
                    coords = [hex(left),hex(right)]
                    base = synthesize_cyclic_logical(lift,chart,sector=sector,coordinates=coords)
                    baseword = sum(1 << j for j in base["operator"])
                    opt = minimize_cyclic_coset(lift,chart,sector=sector,coordinates=coords)
                    value = min((baseword ^ shift).bit_count() for shift in span)
                    assert opt["status"] == "exact"
                    assert opt["lower_bound"] == opt["upper_bound"] == value
                    rho = int(opt["boundary_multiplier"],16)
                    assert rho.bit_length() <= order-dim
                    shifted = baseword
                    for row in positions(rho):
                        shifted ^= rows[row]
                    assert shifted.bit_count() == value


def test_circular_arc_rotation_and_tail_canonicalization():
    meter = ArithmeticBudget()
    assert _arc(0,9,meter) == (0,0)
    assert _arc(1<<7,9,meter) == (7,0)
    assert _arc((1<<8)|1|2,9,meter) == (8,2)
    assert _arc(1|(1<<3)|(1<<6),9,meter) == (0,6)
    order=11
    # Both factors have weight four, with their minimal windows at unrelated origins.
    lift = _candidate([0,1,2,3],[0,1,order-1,order-2],order)
    chart = certify_cyclic_quotient(lift)["certificate"]
    limits = CosetTrellisLimits()
    parsed, sector, _, base = admit_coset(lift,chart,"z",["0x1","0x0"],limits,meter)
    layout = plan_layout(sector,base,parsed,meter)
    assert layout.offsets == (9,8) and layout.spans == (3,3)
    assert layout.taps == (15,15)
    for tapped,ref,c in zip(layout.references,base,layout.offsets):
        assert all(((tapped>>i)&1) == ((ref>>((i+c)%order))&1) for i in range(order))
    result = minimize_cyclic_coset(lift,chart,sector="z",coordinates=["0x1","0x0"])
    assert result["status"] == "exact"
    assert result["usage"]["starts_completed"] == 1 << max(0,layout.memory-(order-layout.input_bits))


def test_traceback_zero_memory_keeps_parallel_branch_inputs():
    layout = Layout(5,(0,0),(0,0),(1,0),(0b11111,0),5)
    limits = CosetTrellisLimits()
    work = forward.TrellisWork(limits)
    assert forward.solve(layout,5,limits,work) == (0,0b11111)
    assert work.usage["starts_completed"] == 1 and work.usage["traceback_entries"] == 5


def test_exponential_state_count_is_guarded_and_fixed_tail_can_force_one_start():
    layout = Layout(10**15+1,(0,0),(10**15,1),(0,0),(0,0),10**15)
    with pytest.raises(WorkLimitExceeded, match="max_states"):
        state_count(layout, CosetTrellisLimits(max_span=10**15))
    lift = _candidate([0,2],[0,2],8)
    cert = certify_cyclic_quotient(lift)["certificate"]
    result = minimize_cyclic_coset(lift,cert,sector="z",coordinates=["0x1","0x0"])
    assert result["status"] == "exact" and result["geometry"]["memory"] == 2
    assert result["usage"]["starts_completed"] == 1


def test_long_four_tap_family_improves_a_fixed_class_without_physical_lowering(monkeypatch):
    L = 127
    source, chart = case(L)
    monkeypatch.setattr(LiftedProduct,"lower",forbidden)
    monkeypatch.setattr(LiftedProduct,"symbolic_checks",forbidden)
    result = minimize_cyclic_coset(source,chart,sector="z",coordinates=["0x1","0x0"])
    assert result["status"] == "exact" and result["lower_bound"] == result["upper_bound"] == 52
    assert result["geometry"]["memory"] == 4
    assert result["geometry"]["input_bits"] == 126
    assert result["usage"]["starts_completed"] == 8
    assert result["usage"]["traceback_entries"] == L*16
    assert int(result["boundary_multiplier"],16).bit_length() <= 126


def test_all_budget_cutoffs_retain_a_feasible_original_upper():
    lift, chart = case(13)
    coords = ["0x1","0x0"]
    limits = CosetTrellisLimits()
    def run(policy):
        return minimize_cyclic_coset(lift,chart,sector="z",coordinates=coords,limits=policy)
    full = run(limits)
    usage = full["usage"]
    caps = {"max_span":4,"max_states":16,"max_metric_entries":32,
            "max_state_visits":usage["state_visits"],"max_transitions":usage["transitions"],
            "max_traceback_entries":usage["traceback_entries"]}
    for key, cap in caps.items():
        assert run(replace(limits,**{key:cap}))["status"] == "exact"
        bounded = run(replace(limits,**{key:cap-1}))
        assert bounded["status"] == "bounded" and bounded["boundary_multiplier"] == "0x0"
        assert bounded["lower_bound"] == 1 and bounded["upper_bound"] == 26
        assert bounded["chart_certificate"] == chart
    late = run(replace(limits,quotient=replace(limits.quotient,max_steps=usage["algebra_steps"]-1)))
    assert late["status"] == "bounded" and late["upper_bound"] == 26
    pre = ArithmeticBudget()
    admit_coset(lift,chart,"z",coords,limits,pre)
    bound = run(replace(limits,quotient=replace(limits.quotient,max_steps=pre.used)))
    assert bound["status"] == "bounded" and bound["upper_bound"] == 26 and bound["geometry"] is None
    refused = run(replace(limits,quotient=replace(limits.quotient,max_steps=pre.used-1)))
    assert refused["status"] == "budget_exhausted" and refused["upper_bound"] is None


def test_empty_class_and_rank_zero_do_not_allocate_a_trellis(monkeypatch):
    from qeclang.analysis.cyclic_quotient.trellis import producer
    monkeypatch.setattr(producer,"solve",forbidden)
    limits = CosetTrellisLimits(max_states=0,max_span=0,max_transitions=0)
    unit = _candidate([0],[0],5)
    chart = certify_cyclic_quotient(unit)["certificate"]
    result = minimize_cyclic_coset(unit,chart,sector="x",coordinates=["0x0","0x0"],limits=limits)
    assert result["status"] == "exact" and result["lower_bound"] == 0 and result["geometry"] is None
    bad = minimize_cyclic_coset(unit,chart,sector="x",coordinates=["0x1","0x0"],limits=limits)
    assert bad["status"] == "invalid_record" and bad["lower_bound"] is None
    free = _candidate([],[],9)
    chart = certify_cyclic_quotient(free)["certificate"]
    one = minimize_cyclic_coset(free,chart,sector="z",coordinates=["0x1","0x0"],limits=limits)
    assert one["status"] == "exact" and one["upper_bound"] == 1 and one["usage"]["state_visits"] == 0
    singleton = minimize_cyclic_coset(free,chart,sector="z",coordinates=["0x1ff","0x3"],limits=limits)
    assert singleton["status"] == "exact" and singleton["lower_bound"] == singleton["upper_bound"] == 11
    assert singleton["geometry"] is None and singleton["boundary_multiplier"] == "0x0"
