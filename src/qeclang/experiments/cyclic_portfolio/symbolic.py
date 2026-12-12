"""Select bounded quotient evidence before lowering a cyclic component."""
from dataclasses import replace
from itertools import islice

from qeclang.algebra.binary import set_bits
from qeclang.analysis.cyclic_quotient import synthesize_cyclic_logical
from qeclang.analysis.cyclic_quotient.distance import CyclicDistanceLimits, certify_cyclic_distance
from qeclang.analysis.cyclic_quotient.low_weight import CyclicLowWeightLimits, certify_cyclic_low_weight
from qeclang.analysis.cyclic_quotient.trellis import CosetTrellisLimits


def exclusions(child, chart, quotient, graph, work):
    cap = min(work.remaining, work.limits.max_layer_steps)
    if not cap:
        return
    # Reserve independent, disjoint quotas for rechecking the chart and matching supports.
    policy = CyclicLowWeightLimits(quotient=replace(quotient, max_steps=cap//2),
                                   max_steps=cap - cap//2,
                                   max_obligations=min(50_000, work.limits.execution.max_exclusion_indices))
    proof = certify_cyclic_low_weight(child, chart, limits=policy)
    work.record("low_weight", proof["status"], proof["steps"] + proof["chart_steps"], proof["reason"],
                excluded_through=proof["excluded_through"])
    if proof["status"] in ("exact", "bounded"):
        graph.improve("layers", "low_weight", proof, proof["lower_bound"], proof["upper_bound"])


def _pairs(degree):
    mask = (1 << degree) - 1
    for p, q in dict.fromkeys(((1, 0), (0, 1), (1 << (degree-1), 1), (mask, mask))):
        for sector in ("x", "z"):
            yield sector, [hex(p), hex(q)]


def probes(child, chart, quotient, graph, work):
    best, weight = None, graph.upper
    pairs = _pairs(chart["claim"]["k"] // 2)
    for sector, pair in islice(pairs, work.limits.max_probes):
        if not work.remaining or weight == graph.lower:
            break
        result = synthesize_cyclic_logical(child, chart, sector=sector, coordinates=pair,
                                            limits=replace(quotient, max_steps=work.remaining))
        work.record("logical", result["status"], result["steps"], result["reason"], sector=sector,
                    coordinates=pair, weight=result["weight"], dual_weight=result["dual_weight"])
        if result["status"] == "logical":
            candidate = min(result["weight"], result["dual_weight"])
            if candidate < weight:
                best, weight = result, candidate
    if best is not None:
        graph.improve("probe", "logical", best, 1, weight)


def _span(terms, order):
    if not terms:
        return 0
    gaps = (b-a for a, b in zip(terms, (*terms[1:], terms[0]+order)))
    return order - max(gaps)


def orbits(child, chart, quotient, graph, work):
    cap = min(work.remaining, work.limits.max_orbit_work)
    if not cap:
        return
    k = chart["claim"]["k"]
    words = tuple(int(chart["sectors"]["z"][key], 16) for key in ("s", "t"))
    selection = sum(word.bit_count() for word in words)
    if selection >= cap:
        work.record("orbits", "skipped", 0, "insufficient work to examine both supports")
        return
    span = max(_span(tuple(set_bits(word)), chart["order"]) for word in words)
    cap -= selection
    count = min(128, cap//32)
    if span > work.limits.max_span or (count*chart["order"] + 1).bit_length() <= k:
        work.record("orbits", "skipped", selection, "span exceeds policy or complete coverage cannot fit",
                    span=span)
        return
    # Reserve space for state visits, transitions, rotations and candidate scans.
    scans, shifts = min(4096, cap//32), min(32_768, cap//16)
    transitions, visits = 3*cap//8, 3*cap//8
    algebra = cap - scans - shifts - transitions - visits
    trellis = CosetTrellisLimits(quotient=replace(quotient, max_steps=algebra),
                                 max_span=work.limits.max_span, max_transitions=transitions,
                                 max_state_visits=visits)
    policy = CyclicDistanceLimits(trellis=trellis, max_candidates=scans, max_orbits=count,
                                  max_orbit_steps=shifts, max_transitions=transitions,
                                  max_state_visits=visits, max_algebra_steps=algebra,
                                  max_record_bytes=min(4_000_000, work.limits.program.max_bytes))
    result = certify_cyclic_distance(child, chart, limits=policy)
    used = result["usage"]
    steps = selection + sum(used[k] for k in ("algebra_steps", "orbit_steps", "transitions",
                                              "state_visits", "candidates"))
    work.record("orbits", result["status"], steps, result["reason"], span=span, usage=used,
                covered_labels=result["covered_labels"])
    if result["status"] in ("bounded", "exact"):
        graph.improve("orbit", "distance", result, result["lower_bound"], result["upper_bound"])
