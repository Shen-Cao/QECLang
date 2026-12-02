from collections import Counter
from dataclasses import replace
from itertools import product

from qeclang.analysis.cyclic_quotient import certify_cyclic_quotient, check_cyclic_quotient, synthesize_cyclic_logical
from qeclang.analysis.cyclic_quotient.distance import CyclicDistanceLimits, certify_cyclic_distance
from qeclang.analysis.cyclic_quotient.distance import producer as cover
from qeclang.analysis.cyclic_quotient.trellis import producer as trellis
from qeclang.analysis.distance import css_distance
from qeclang.constructions.records import canonical_json
from qeclang.experiments.study import _candidate


def sites(word):
    return [j for j in range(word.bit_length()) if word>>j & 1]


def run(lift, policy=CyclicDistanceLimits()):
    proof = certify_cyclic_quotient(lift)["certificate"]
    return certify_cyclic_distance(lift,proof,limits=policy)


def weight_of_winner(lift, result):
    witness = result["winner"]
    op = synthesize_cyclic_logical(lift,result["chart_certificate"],sector="z", coordinates=witness["coordinates"])
    assert op["status"] == "logical"
    physical = sum(1 << i for i in op["operator"])
    for j in sites(int(witness["boundary_multiplier"],16)):
        physical ^= lift.lower().hz.rows[j]
    return physical.bit_count()


def test_small_full_css_distance_and_raw_winner_in_both_sectors():
    for order in range(1,5):
        for a,b in product(range(1<<order),repeat=2):
            lift = _candidate(sites(a),sites(b),order)
            code = lift.lower()
            result = run(lift)
            assert result["n"] == code.n and result["k"] == code.k
            if code.k == 0:
                assert result["status"] == "no_logicals" and result["coverage_complete"]
                assert result["winner"] is result["lower_bound"] is result["upper_bound"] is None
                continue
            d = css_distance(code,"z").lower_bound
            assert result["status"] == "exact"
            assert result["lower_bound"] == result["upper_bound"] == d == css_distance(code,"x").lower_bound
            assert weight_of_winner(lift,result) == d
            assert result["coverage_complete"] or d == 1


def test_shift_orbit_counts_include_repeated_roots_and_unequal_sector_divisors():
    for order, a, b, periods, divisor_pair in [
        (6,[0,4],[0,1,2,3],{1:3, 2:6},("0x5","0x5")),
        (7,[0,6,4],[0,2,3,4],{7:9},("0xb","0xd")),
        (15,[0,14,13],[0,1,3,4],{3:5},("0x7","0x7")),
    ]:
        result = run(_candidate(a,b,order))
        chart = result["chart_certificate"]
        assert tuple(chart["sectors"][s]["g"] for s in ("z","x")) == divisor_pair
        assert result["lower_bound"] == result["upper_bound"] == 3
        assert result["coverage_complete"] and result["covered_labels"]+1 == 1<<result["k"]
        assert Counter(row["period"] for row in result["orbits"]) == periods
        assert all("chart_certificate" not in row["coset"] for row in result["orbits"])
        assert result["usage"]["record_bytes"] == sum(len(canonical_json(row)) for row in result["orbits"])


def test_cover_shares_chart_and_fixed_tap_layout_without_resetting_global_work(monkeypatch):
    lift = _candidate([0,14,13],[0,1,3,4],15)
    chart = certify_cyclic_quotient(lift)["certificate"]
    source_cost = check_cyclic_quotient(lift,chart)["steps"]
    counts = {"chart":0,"layout":0}
    admit, plan = cover.admit_chart, cover.plan_layout
    def chart_once(*a,**kw):
        counts["chart"] += 1
        return admit(*a,**kw)
    def layout_once(*a,**kw):
        counts["layout"] += 1
        return plan(*a,**kw)
    def forbidden(*a,**kw):
        raise AssertionError("inner minimizer unexpectedly repeated full chart admission")
    monkeypatch.setattr(cover,"admit_chart",chart_once)
    monkeypatch.setattr(cover,"plan_layout",layout_once)
    monkeypatch.setattr(trellis,"admit_coset",forbidden)
    result = certify_cyclic_distance(lift,chart)
    assert counts == {"chart":1,"layout":1} and len(result["orbits"]) == 5
    leaves = [r["coset"]["usage"] for r in result["orbits"]]
    for key in ("algebra_steps","transitions","state_visits"):
        initial = source_cost if key == "algebra_steps" else 0
        assert result["usage"][key] == initial + sum(leaf[key] for leaf in leaves)
    assert result["usage"]["peak_traceback_entries"] == max(leaf["traceback_entries"] for leaf in leaves)


def test_cutoffs_never_count_incomplete_orbits_and_keep_a_feasible_upper():
    lift = _candidate([0,14,13],[0,1,3,4],15)
    base = CyclicDistanceLimits()
    full = run(lift,base)
    for name,limit in (("max_candidates",0),("max_orbit_steps",2),("max_orbits",0),("max_record_bytes",0)):
        row = run(lift,replace(base,**{name:limit}))
        assert row["status"] == "bounded" and row["winner"]["coordinates"] == ["0x0","0x1"]
        assert row["covered_labels"] == 0 and not row["coverage_complete"] and row["lower_bound"] == 1
    part = run(lift,replace(base,max_orbits=1))
    assert part["status"] == "bounded" and part["covered_labels"] == 3
    assert part["lower_bound"] == 1 and len(part["orbits"]) == 1
    for key,used in (("max_candidates","candidates"),("max_orbit_steps","orbit_steps"),
                     ("max_algebra_steps","algebra_steps"),("max_record_bytes","record_bytes")):
        assert run(lift,replace(base,**{key:full["usage"][used]}))["status"] == "exact"
    chart = full["chart_certificate"]
    bound = check_cyclic_quotient(lift,chart)["steps"]
    assert run(lift,replace(base,max_algebra_steps=bound))["status"] == "bounded"
    no_proof = run(lift,replace(base,max_algebra_steps=bound-1))
    assert no_proof["status"] == "budget_exhausted" and no_proof["upper_bound"] is None


def test_discarded_leaf_can_improve_independent_winner_without_coverage():
    lift = _candidate([0,5,4],[0,1,3,4],6)
    empty = run(lift,CyclicDistanceLimits(max_record_bytes=0))
    discarded = run(lift,CyclicDistanceLimits(max_record_bytes=1))
    assert (empty["upper_bound"],discarded["upper_bound"]) == (3,2)
    assert discarded["status"] == "bounded" and discarded["lower_bound"] == 1
    assert discarded["orbits"] == [] and discarded["covered_labels"] == 0 and not discarded["coverage_complete"]
    assert discarded["usage"]["record_bytes"] == 0 < discarded["usage"]["transitions"]
    assert weight_of_winner(lift,discarded) == 2


def test_full_coverage_with_bounded_leaves_and_zero_remaining_dp_work():
    lift = _candidate([0,1],[0,1],12)
    baseline = run(lift,CyclicDistanceLimits(max_candidates=0))
    for opts in ({"max_transitions":0}, {"max_state_visits":0}):
        result = run(lift,CyclicDistanceLimits(**opts))
        assert result["usage"]["transitions"] == 0 and result["coverage_complete"]
        assert result["status"] == "bounded" and result["lower_bound"] == 1
        assert result["upper_bound"] < baseline["upper_bound"] and weight_of_winner(lift,result) == result["upper_bound"]
        assert any(row["coset"]["status"] == "bounded" for row in result["orbits"])


def test_astronomical_label_domain_can_return_exact_weight_one_or_a_partial_bound(monkeypatch):
    all_zero = _candidate([],[],4096)
    zero_caps = CyclicDistanceLimits(max_candidates=0,max_orbits=0,max_orbit_steps=0,max_record_bytes=0)
    with monkeypatch.context() as m:
        m.setattr(cover,"_Cover",lambda *a: (_ for _ in ()).throw(AssertionError("unnecessary class scan")))
        result = run(all_zero,zero_caps)
        assert result["k"] == 8192 and result["status"] == "exact" and result["upper_bound"] == 1
        assert result["covered_labels"] == 0 and not result["coverage_complete"]
    big = _candidate([0,128],[0,128],256)
    partial = run(big,replace(zero_caps,max_candidates=1,max_orbits=1,max_orbit_steps=1,max_record_bytes=5000))
    assert partial["k"] == 256 and partial["status"] == "bounded" and partial["lower_bound"] == 1
