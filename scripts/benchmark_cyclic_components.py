"""Reproduce direct-sum factorization, child distance and transport checks on scalar cyclic lifts."""
from collections import Counter
from copy import deepcopy
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path

from benchmark_binomial_distance import forbid_physical_lowering, require
from cyclic_components.cases import LIMITS, LIMITED, direct_orbits, specimens
from cyclic_components.controls import controls
from cyclic_components.physical import check_rows, finite
from cyclic_quotient.verification import timed
from qeclang.analysis.binomial_distance import certify_binomial_distance, check_binomial_distance
from qeclang.analysis.component_distance import certify_component_distance, check_component_distance, transport_component_distance
from qeclang.constructions.cyclic_components import admit_cyclic_components, factor_cyclic_components
from qeclang.constructions.records import canonical_json
from qeclang.experiments.study import _candidate
from qeclang.provenance import runtime_provenance


SCHEMA = "qeclang.component_validation.v1"
EXPECTED = {"census": 1364, "orbit15": 5, "binomial": 1, "a2": 2, "large_orbit": 1, "large_binomial": 1}
CLAIMS = ("n", "k", "rank_x", "rank_z", "lower_bound", "upper_bound", "d_x", "d_z", "distance")


def observe(group, spec, expected, evidence_cache):
    order, a, b = spec
    lift = _candidate(a, b, order)
    limits = LIMITED if group == "a2" else LIMITS
    large = group.startswith("large_")
    row = {"kind": "source", "case": group, "order": order, "a": a, "b": b,
           "status": "error", "nanoseconds": Counter()}
    try:
        factor = row["factor"] = timed(row, "factor", factor_cyclic_components, lift, limits=limits.factor)
        relation = timed(row, "factor_reader", admit_cyclic_components, lift, factor["certificate"], limits=limits.factor)
        if group == "large_orbit":
            require((relation.copies, relation.child_order) == (2**1024, 15), "large non-binomial split differs")
        if group == "large_binomial":
            require((relation.copies, relation.child_order) == (2**255+1, (2**127+1)**2), "large binomial split differs")
        row["mapping"] = timed(row, "map_check", check_rows, relation, a, b, full=not large)
        if not large:
            row["physical"] = timed(row, "physical_oracle", finite, lift, relation, a, b)
        with forbid_physical_lowering():
            result = row["result"] = timed(row, "factor_and_distance", certify_component_distance, lift, limits=limits)
            check = row["inspection"] = timed(row, "composition_reader", check_component_distance, lift, result, limits=limits)
            require(check["status"] == "checked" and
                    all(check[key] == result[key] for key in CLAIMS), "transported parameters failed inspection")
            require(result["factor_certificate"] == factor["certificate"] and result["n"] == 2*order,
                    "distance calculation used a different factorization")
            if group != "census":
                child_fp = relation.child_fingerprint
                archived = child_fp in evidence_cache
                if not archived:
                    evidence_cache[child_fp] = deepcopy(result["child_evidence"])
                reused = timed(row, "transport", transport_component_distance, lift, factor["certificate"],
                               evidence_cache[child_fp], limits=limits)
                reused_check = timed(row, "transport_reader", check_component_distance, lift, reused, limits=limits)
                require(reused_check["status"] == "checked" and
                        all(reused_check[key] == result[key] for key in CLAIMS), "archived child replay changed a claim")
                require(not any(reused["usage"][key] for key in ("chart_steps", "binomial_steps", "orbit")),
                        "archived transport charged fresh child production")
                row["reuse"] = {"previous_source": archived, "status": reused["status"], "usage": reused["usage"],
                                "evidence_sha256": sha256(canonical_json(evidence_cache[child_fp]).encode()).hexdigest()}
        if not large:
            validate_physical(row, result)
        if expected is not None:
            k, distance = expected
            require(result["k"] == k and (distance is None or result["distance"] == distance),
                    "transported parameters disagree with analytic or published fixture")
        if group in ("orbit15", "a2", "large_orbit"):
            direct = row["direct"] = direct_orbits(row, lift, limits.orbit)
            if group == "large_orbit":
                require(direct["chart_status"] == "budget_exhausted", "direct huge parent unexpectedly admitted")
            else:
                require(direct["k"] == result["k"] and max(direct["lower_bound"], result["lower_bound"]) <=
                        min(direct["upper_bound"], result["upper_bound"]), "direct parent intervals disagree")
        if group == "large_binomial":
            with forbid_physical_lowering():
                direct = timed(row, "direct_binomial", certify_binomial_distance, lift, limits=limits.binomial)
                reread = timed(row, "direct_binomial_reader", check_binomial_distance, lift, direct["certificate"],
                               limits=limits.binomial)
            require(reread["status"] == "checked" and reread["distance"] == result["distance"] and
                    reread["k"] == result["k"], "direct binomial proof disagrees with the transported result")
            row["direct"] = {"status": direct["status"], "k": direct["k"], "distance": direct["distance"],
                             "producer_steps": direct["steps"], "reader_steps": reread["steps"]}
        row["status"] = "checked"
    except Exception as error:
        row["reason"] = f"{type(error).__name__}: {error}"[:4096]
    return row


def validate_physical(row, result):
    physical = row["physical"]
    require(result["k"] == physical["parent_k"] and
            (result["rank_x"], result["rank_z"]) == tuple(physical["parent"][s]["rank"] for s in ("x", "z")),
            "transported ranks disagree with parent physical rows")
    if result["k"] == 0:
        require(result["status"] == "no_logicals" and result["upper_bound"] is None and
                result["lower_bound"] is None, "zero dimension released a finite distance")
    else:
        lo, hi = result["lower_bound"], result["upper_bound"]
        for s in ("x", "z"):
            child = physical["child"][s]
            parent = physical["parent"][s]
            require(max(lo, parent["lower"], child["lower"]) <= min(hi, parent["upper"], child["upper"]),
                    "transported interval contradicts physical-sector bounds")


def main():
    root = Path(__file__).resolve().parent
    files = ("benchmark_cyclic_components.py", "cyclic_components/cases.py", "cyclic_components/physical.py",
             "cyclic_components/controls.py", "abelian_binomial_oracle.py", "cyclic_quotient/physical_oracle.py",
             "cyclic_quotient/distance_trial.py", "cyclic_quotient/coset_trial.py", "cyclic_quotient/verification.py",
             "benchmark_binomial_distance.py")

    def hashes():
        return {name: sha256((root/name).read_bytes()).hexdigest() for name in files}

    runtime, scripts = runtime_provenance(), hashes()

    def emit(record):
        print(json.dumps({"schema": SCHEMA, "runtime": runtime, "scripts": scripts, **record},
                         sort_keys=True, allow_nan=False))

    emit({"kind": "protocol", "limits": asdict(LIMITS), "limited_orbits": asdict(LIMITED),
          "finite_packed_axis": 900, "finite_packed_bits": 1_100_000,
          "physical_candidates_per_larger_sector": 250_000, "larger_oracle_weight_limit": 3})
    counts, failures, cache = Counter(), [], {}
    for group, spec, expected in specimens():
        row = observe(group, spec, expected, cache)
        emit(row)
        counts[group] += 1
        if row["status"] != "checked":
            failures.append((group, spec, row["reason"]))
    controls_seen = 0
    try:
        for row in controls():
            emit(row)
            controls_seen += 1
            if row["status"] != "checked":
                failures.append(("control", row["case"]))
    except Exception as error:
        failures.append(("control_setup", f"{type(error).__name__}: {error}"[:4096]))
    stable = hashes() == scripts and runtime == runtime_provenance()
    ok = stable and counts == EXPECTED and controls_seen == 15 and not failures
    emit({"kind": "summary", "counts": counts, "controls": controls_seen, "failed": failures,
          "source_stable": stable, "valid_campaign": ok})
    return 0 if ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
