"""Conditional distance bounds and physical attestations on particular cyclic lifts."""
from collections import Counter
from dataclasses import replace
from itertools import product
import json

from benchmark_binomial_distance import forbid_physical_lowering, require
from cyclic_quotient.physical_oracle import multiply_by_translates
from cyclic_quotient.publications import PRIMARY
from cyclic_quotient.verification import timed
from divisor_bound.physical import physical, verify_materialized
from qeclang.analysis.cyclic_quotient import CyclicQuotientLimits, certify_cyclic_quotient
from qeclang.analysis.cyclic_quotient.logical_check import check_cyclic_logical
from qeclang.analysis.divisor_bound import (
    DivisorBoundLimits, certify_divisor_bound, check_divisor_bound, materialize_divisor_bound,
)
from qeclang.constructions.cyclic_domain import CyclicDivisorSpec
from qeclang.constructions.records import canonical_json
from qeclang.experiments.study import _candidate


TARGET = 4
LIMITS = DivisorBoundLimits()
READER = replace(LIMITS, max_order=512, max_terms=12, max_candidates=0)
CHART = CyclicQuotientLimits(max_order=512, max_terms=12)


def _lift(order, s, t):
    return _candidate(tuple(sorted(-j % order for j in s)), t, order)


def _check_bound(row, spec):
    row["spec"] = spec.to_dict()
    with forbid_physical_lowering():
        proof = row["result"] = timed(row, "producer", certify_divisor_bound, spec, target=TARGET, limits=LIMITS)
        wire = canonical_json(proof)
        row["receipt_bytes"] = len(wire.encode())
        check = row["inspection"] = timed(row, "reader", check_divisor_bound, spec, json.loads(wire),
                                          target=TARGET, limits=READER)
    d = spec.divisor
    if spec.weight_a % 2 == spec.weight_b % 2 == 0 and d.bit_count() % 2:
        d ^= d << 1
    if spec.weight_a and spec.weight_b and d == 1:
        require(proof["status"] == "unavailable" and check["status"] == "no_evidence" and
                check["upper_bound"] is None, "unconstrained domain asserted an annihilator")
        return None
    require(proof["status"] == "bounded" and check["status"] == "checked" and
            all(check[k] == proof[k] for k in ("word", "upper_bound", "method", "verdict")),
            "independent reader disagrees with the bound")
    word = int(check["word"], 16)
    upper = word.bit_count()
    require(0 < word < 1 << spec.order and upper == check["upper_bound"] and
            check["verdict"] == ("ruled_out" if upper < TARGET else "unresolved"), "incorrect threshold decision")
    if not spec.weight_a or not spec.weight_b:
        require(upper == 1 and proof["method"] == "empty_seed", "empty seed failed to yield a singleton")
    else:
        require(not multiply_by_translates(d, word, spec.order), "word does not annihilate the forced divisor")
    return word


def _member(row, spec, s, t, word, chart=None):
    lift = _lift(spec.order, s, t)
    facts = timed(row, "physical", physical, lift, s, t, word)
    counts = row["counts"]
    counts["members"] += 1
    if not facts["k"]:
        counts["no_logicals"] += 1
        return
    if facts["distance"]:
        row["distances"][str(facts["distance"])] += 1
    if word is None:
        counts["without_bound"] += 1
        return
    if facts["distance"]:
        counts["tight" if facts["distance"] == word.bit_count() else "loose"] += 1
    location = "/".join(facts["placements"])
    row["placements"][location] += 1
    with forbid_physical_lowering():
        if chart is None:
            chart = timed(row, "member_chart", certify_cyclic_quotient, lift, limits=CHART)
        require(chart["status"] == "certified" and chart["k"] == facts["k"], "native and quotient dimensions differ")
        logical = timed(row, "materialize", materialize_divisor_bound,
                        spec, row["result"], lift, chart["certificate"], limits=CHART)
        require(logical["status"] == "logical", "materialization failed: " + str(logical["reason"]))
        review = timed(row, "logical_reader", check_cyclic_logical, lift, json.loads(canonical_json(logical)),
                       limits=CHART)
    require(review["status"] == "checked" and review["sector"] == "z" and review["weight"] == word.bit_count(),
            "physical logical refused by independent witness checker")
    timed(row, "pairing", verify_materialized, logical, s, t, spec.order, word, facts)
    counts["materialized"] += 1
    if row["kind"] != "census" or location not in row["examples"]:
        key = location if row["kind"] == "census" else str(counts["members"])
        row["examples"][key] = {"s": s, "t": t, "native": facts, "witness": logical, "inspection": review}


def _small(row, args, left, right):
    spec = CyclicDivisorSpec(*args)
    word = _check_bound(row, spec)
    for s, t in product(left, right):
        _member(row, spec, s, t, word)


def _published(row, paper):
    name, order, k, s, t, interval = paper
    row["literature"] = {"source": PRIMARY, "id": name, "reported_k": k, "reported_distance_interval": interval}
    chart = timed(row, "member_chart", certify_cyclic_quotient, _lift(order, s, t), limits=CHART)
    require(chart["status"] == "certified" and chart["k"] == k, "published dimension differs")
    divisor = int(chart["certificate"]["sectors"]["z"]["g"], 16)
    spec = CyclicDivisorSpec(order, divisor, len(s), len(t))
    word = _check_bound(row, spec)
    _member(row, spec, s, t, word, chart)


def _repeated(row):
    m = 256
    spec = CyclicDivisorSpec(2*m, (1 << m) | 1, 4, 4)
    word = _check_bound(row, spec)
    require(word.bit_count() == 2, "expected a weight-two annihilator")
    for i in (1, m//2, m-1):
        support = (0, i, m, i+m)
        _member(row, spec, support, support, word)


def observe(kind, *inputs):
    row = {"kind": kind, "status": "error", "counts": Counter(), "distances": Counter(),
           "placements": Counter(), "examples": {}, "nanoseconds": Counter()}
    try:
        {"census": _small, "published": _published, "repeated_root": _repeated}[kind](row, *inputs)
        row["status"] = "checked"
    except Exception as exc:
        row["reason"] = f"{type(exc).__name__}: {exc}"[:4096]
    return row
