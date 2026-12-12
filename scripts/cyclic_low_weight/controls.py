"""Stabilizer, logical and refusal controls for symbolic low-weight evidence."""
from copy import deepcopy
from dataclasses import replace

from benchmark_binomial_distance import require
from qeclang.analysis.cyclic_quotient import certify_cyclic_quotient
from qeclang.analysis.cyclic_quotient.low_weight import (
    CyclicLowWeightLimits, certify_cyclic_low_weight, check_cyclic_low_weight,
)
from qeclang.experiments.study import _candidate


LIMITS = CyclicLowWeightLimits()
PAIR = 6, (0, 2, 3, 5), (0, 1)
TRIPLE = 12, (0, 1, 4, 9), (0, 1, 2)
WINNER = 5, (0, 1), (0, 3)


def _fixture(spec):
    order, a, b = spec
    lift = _candidate(a, b, order)
    chart = certify_cyclic_quotient(lift, limits=LIMITS.quotient)
    result = certify_cyclic_low_weight(lift, chart["certificate"], limits=LIMITS)
    require(check_cyclic_low_weight(lift, result, limits=LIMITS)["status"] == "checked",
            "control source failed inspection before mutation")
    return lift, result


def _row(name, ok, result, inspection=None):
    return {"case": name, "kind": "control", "status": "checked" if ok else "error",
            "result": result, "inspection": inspection}


def _reject(name, lift, changed):
    check = check_cyclic_low_weight(lift, changed, limits=LIMITS)
    ok = check["status"] == "invalid_record" and check["distance"] is check["lower_bound"] is check["upper_bound"] is None
    return _row(name, ok, changed, check)


def controls():
    pair_lift, pair = _fixture(PAIR)
    triple_lift, triple = _fixture(TRIPLE)
    winner_lift, winner = _fixture(WINNER)
    for name, lift, row, weight in (("pair", pair_lift, pair, 2), ("triple", triple_lift, triple, 3)):
        missing, wrong = deepcopy(row), deepcopy(row)
        missing["proof"]["layers"][weight-1].pop()
        wrong["proof"]["layers"][weight-1][0]["multiplier"] = "0x0"
        yield _reject("omitted_"+name, lift, missing)
        yield _reject("false_multiplier_"+name, lift, wrong)

    zero_label, wrong_weight = deepcopy(winner), deepcopy(winner)
    zero_label["proof"]["witness"]["coordinates"] = ["0x0", "0x0"]
    wrong_weight["proof"]["witness"]["sites"].pop()
    yield _reject("trivial_winner_class", winner_lift, zero_label)
    yield _reject("missing_winner_site", winner_lift, wrong_weight)
    yield _reject("foreign_chart", triple_lift, {**triple, "chart_certificate": pair["chart_certificate"]})
    yield _reject("forged_upper", triple_lift, {**triple, "upper_bound": 3})

    no_chart = replace(LIMITS, quotient=replace(LIMITS.quotient, max_steps=0))
    refused = certify_cyclic_low_weight(pair_lift, pair["chart_certificate"], limits=no_chart)
    yield _row("chart_refusal", refused["status"] == "budget_exhausted" and refused["k"] is None and
               refused["distance"] is None, refused)

    for name, lift, row, depth in (("pair", pair_lift, pair, 1), ("triple", triple_lift, triple, 2)):
        small = replace(LIMITS, max_obligations=0)
        partial = certify_cyclic_low_weight(lift, row["chart_certificate"], limits=small)
        check = check_cyclic_low_weight(lift, partial, limits=LIMITS)
        ok = (partial["status"] == "bounded" and check["status"] == "checked" and
              check["excluded_through"] == depth and check["lower_bound"] == depth+1 and
              check["upper_bound"] == row["upper_bound"] and check["distance"] is None)
        yield _row("obligation_refusal_"+name, ok, partial, check)
    stop = check_cyclic_low_weight(triple_lift, triple, limits=replace(LIMITS, max_steps=0))
    yield _row("reader_refusal", stop["status"] == "budget_exhausted" and stop["distance"] is None and
               stop["lower_bound"] == 1 and stop["upper_bound"] == 5, triple, stop)
