"""Targeted tests of orbit coverage, retained witnesses, and independent reader limits."""
from collections import Counter
from copy import deepcopy
from dataclasses import replace

from benchmark_binomial_distance import forbid_physical_lowering, require
from cyclic_quotient import distance_oracle as oracle
from cyclic_quotient.distance_trial import LIMITS
from cyclic_quotient.verification import setup
from qeclang.analysis.cyclic_quotient import certify_cyclic_quotient
from qeclang.analysis.cyclic_quotient.distance import certify_cyclic_distance
from qeclang.analysis.cyclic_quotient.distance.check import check_cyclic_distance
from qeclang.analysis.cyclic_quotient.distance.materialize import materialize_cyclic_distance_witness
from qeclang.analysis.cyclic_quotient.trellis import minimize_cyclic_coset
from qeclang.analysis.certificates import LogicalWitness, verify_css_logical
from qeclang.constructions.records import canonical_json
from qeclang.experiments.study import _candidate


def controls():
    setup_row = {"nanoseconds": Counter()}
    lift, cert, spaces = setup(setup_row, 6, (0, 4, 5), (0, 1, 3, 4), expand=True)
    full = certify_cyclic_distance(lift, cert, limits=LIMITS)
    require(full["status"] == "exact" and full["upper_bound"] == 2, "unexpected threshold fixture")
    partial = None
    for name, limits, covered, hi in (
        ("zero_candidates", replace(LIMITS, max_candidates=0), 0, 3),
        ("one_shift", replace(LIMITS, max_orbit_steps=1), 0, 3),
        ("one_orbit", replace(LIMITS, max_orbits=1), 3, 2),
        ("discarded_leaf", replace(LIMITS, max_record_bytes=1), 0, 2),
        ("all_labels_unresolved", replace(LIMITS, max_transitions=0), 15, 3)):
        result = certify_cyclic_distance(lift, cert, limits=limits)
        if name == "one_orbit":
            partial = result
        check = check_cyclic_distance(lift, result, limits=LIMITS)
        oracle.check_winner(result, spaces["z"])
        ok = (result["status"] == "bounded" and check["status"] == "checked" and check["attainable"]
              and result["lower_bound"] == check["lower_bound"] == 1 and result["upper_bound"] == check["upper_bound"] == hi
              and check["distance"] is None and result["covered_labels"] == covered
              and result["coverage_complete"] == (covered == 15))
        yield {"kind": "control", "case": name, "status": "checked" if ok else "error",
               "result": result, "reader": check}
    require(partial is not None, "partial-coverage control did not run")
    bad_partial = deepcopy(partial)
    bad_partial.update(status="exact", lower_bound=2, reason=None)
    wrong_period, duplicate, wrong_label, wrong_winner = (deepcopy(full) for _ in range(4))
    wrong_period["orbits"][0]["period"] += 1
    duplicate["orbits"][1] = deepcopy(duplicate["orbits"][0])
    orbit = oracle.physical_orbit(spaces["z"], 1)
    pair = oracle.coords(orbit[1], spaces["z"].d)
    leaf = minimize_cyclic_coset(lift, cert, sector="z", coordinates=pair, limits=LIMITS.trellis)
    wrong_label["orbits"][0] = {"coordinates": pair, "period": len(orbit),
                                "coset": {k: v for k, v in leaf.items() if k != "chart_certificate"}}
    wrong_winner["winner"]["weight"] += 1
    for label, value in (("unsupported_lower", bad_partial), ("wrong_period", wrong_period),
                         ("duplicate_representative", duplicate), ("nonminimal_representative", wrong_label),
                         ("wrong_winner_weight", wrong_winner)):
        value["usage"]["record_bytes"] = sum(len(canonical_json(r)) for r in value["orbits"])
        review = check_cyclic_distance(lift, value, limits=LIMITS)
        yield {"kind": "control", "case": label, "status": "checked" if review["status"] == "invalid_record"
               and review["distance"] is None else "error", "reader": review}

    tight = check_cyclic_distance(lift, full, limits=replace(LIMITS, max_transitions=0))
    ok = (tight["status"] == "budget_exhausted" and tight["attainable"] and tight["distance"] is None
          and tight["lower_bound"] == 1 and tight["upper_bound"] == 2)
    yield {"kind": "control", "case": "independent_reader_refusal", "status": "checked" if ok else "error", "reader": tight}
    physical = materialize_cyclic_distance_witness(lift, partial, limits=LIMITS)
    op, dual = (sum(1 << i for i in physical[k]) for k in ("operator", "dual"))
    ok = physical["status"] == "logical" and verify_css_logical(spaces["z"].native, LogicalWitness("z", op, dual, 2))
    yield {"kind": "control", "case": "materialized_partial_winner", "status": "checked" if ok else "error", "physical": physical}
    for label, size, a, b, expected in (("early_one", 2048, (), (), "exact"), ("no_logicals", 4096, (0,), (), "no_logicals")):
        with forbid_physical_lowering():
            subject = _candidate(a, b, size)
            chart = certify_cyclic_quotient(subject)
            caps = replace(LIMITS, max_candidates=0, max_orbit_steps=0, max_orbits=0, max_transitions=0)
            result = certify_cyclic_distance(subject, chart["certificate"], limits=caps)
            review = check_cyclic_distance(subject, result, limits=caps)
        ok = (result["status"] == expected and review["status"] == "checked" and result["orbits"] == []
              and result["usage"]["orbit_steps"] == 0 and review["distance"] == (1 if expected == "exact" else None)
              and result["coverage_complete"] == (expected == "no_logicals"))
        yield {"kind": "control", "case": label, "status": "checked" if ok else "error", "result": result, "reader": review}
