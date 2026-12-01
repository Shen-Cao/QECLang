"""Fixed M4 cyclic-orbit recognition and checked anchor-distance reuse; emit JSONL."""
import argparse
from collections import Counter
from contextlib import closing
from dataclasses import asdict, replace
from hashlib import sha256
import json
from math import gcd
from pathlib import Path
import sqlite3
from time import perf_counter_ns

import benchmark_study_audit as protocol
from qeclang.analysis.certificate_io import presentation_fingerprint
from qeclang.archive import InMemoryEvidenceStore, make_distance_reuse_program, publish
from qeclang.catalog.affine_relation import AffineRelationLimits, affine_metric_relation
from qeclang.constructions.cyclic_affine import AffineLimits, canonical_cyclic, compare_cyclic
from qeclang.constructions.records import ConstructionLimits, from_dict
from qeclang.experiments.assessment import AssessmentLimits, assess_css
from qeclang.experiments.study_trial import read_trial
from qeclang.provenance import runtime_provenance
from qeclang.transforms import permute_qubits
from qeclang.workflow import ExecutionLimits, Program, execute, inspect_run
from qeclang.workflow.lift_relations import comparison_units
from qeclang.workflow.relations import check_relation
from qeclang.workflow.row_equivalence import verify_row_equivalence

SCHEMA = "qeclang.cyclic_orbit_benchmark.v1"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def timed(row, stage, function):
    start = perf_counter_ns()
    try:
        return function()
    finally:
        row.setdefault("nanoseconds", {})[stage] = perf_counter_ns() - start


def error(row, exception):
    row.update(status="failed", error={"type": type(exception).__name__, "reason": str(exception)[:8192]})


def inputs(directory):
    entries, before = {}, {}
    for name, lift, terms, strategy, trials in protocol.CASES:
        path = directory / (name + ".sqlite")
        before[name] = protocol.database_state(path)
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as connection:
            require(connection.execute("SELECT COUNT(*) FROM trials").fetchone()[0] == trials,
                    "input study differs from the fixed trial count")
        for trial in range(trials):
            origin, _ = read_trial(path, trial, max_bytes=4_000_000)
            require(origin["config"] == asdict(protocol.configuration(lift, terms, strategy)),
                    "input study differs from the predeclared M4 configuration")
            key = origin["construction_fingerprint"]
            entries.setdefault(key, {"origin": origin, "occurrences": []})["occurrences"].append(
                {"study": name, "trial": trial})
    return entries, before


def lower(lift):
    return lift.lower(max_bits=1_000_000, max_blocks=4, max_sites=14)


def brute_orbit(lift):
    length = lift.a.orders[0]
    require(length <= 7, "external orbit oracle is limited to this small campaign")
    a, b = ([term[0] for term in matrix.rows[0][0].terms] for matrix in (lift.a, lift.b))
    best, count = None, 0
    for unit in range(length):
        if gcd(unit, length) != 1:
            continue
        for left in range(length):
            for right in range(length):
                value = (tuple(sorted((unit*i+left) % length for i in a)),
                         tuple(sorted((unit*i+right) % length for i in b)))
                best = value if best is None or value < best else best
                count += 1
    return {"canonical_supports": {"a": list(best[0]), "b": list(best[1])}, "actions": count}


def physical_check(source, target, relation):
    require(relation["source"] == presentation_fingerprint(source)
            and relation["target"] == presentation_fingerprint(target), "physical relation endpoint mismatch")
    moved = permute_qubits(source, relation["permutation"])
    check_relation("css.permute", source, moved, {"permutation": relation["permutation"]})
    return list(verify_row_equivalence(moved, target, relation["maps"]))


def assessment_check(value, oracle):
    checked = protocol.oracle_check({"assessment": value}, oracle)
    require(checked["status"] == "compatible" and value["k"] == oracle["k"],
            "assessment disagrees with the finite-set oracle")
    if oracle["k"]:
        require(value["pauli"] is not None and value["inspection"]["status"] == "checked",
                "positive anchor has no completed checked interval")
    return checked


def work_totals(values):
    names = ("rank_records_verified", "initial_witnesses_verified", "exclusion_calls", "exclusion_steps")
    return {name: sum(value["work"][name] for value in values) for name in names}


def run(directory, max_steps):
    runtime = runtime_provenance()
    hashes = {name: sha256(path.read_bytes()).hexdigest() for name, path in
              (("driver", Path(__file__)), ("m4_protocol", Path(protocol.__file__)))}
    entries, before = inputs(directory)
    symbolic = AffineLimits(max_order=7, max_terms=8, max_steps=max_steps, max_bits=1_000_000)
    physical = AffineRelationLimits(symbolic=symbolic, max_axis=32, max_matrix_bits=1_000_000)
    assessment_limits = replace(AssessmentLimits(), max_exclusion_steps=100_000)
    execution = ExecutionLimits(max_candidates=0, max_exclusion_steps=0, max_basis_bits=0)
    admitted = ConstructionLimits(max_factors=1, max_order=7, max_group_size=7, max_rows=1,
                                  max_columns=1, max_entries=2, max_terms=4, max_exponent=7, max_sites=14)
    rows, groups = [], {}
    for key, entry in entries.items():
        row = {"kind": "description", "id": key, "occurrences": entry["occurrences"], "status": "pending"}
        entry["row"] = row
        try:
            entry["lift"] = from_dict(entry["origin"]["construction"], limits=admitted)
            row["construction"] = entry["origin"]["construction"]
            row["oracle"] = timed(row, "external_oracle", lambda: protocol.finite_oracle(entry["origin"]))
            row["orbit_oracle"] = timed(row, "external_orbit_oracle", lambda: brute_orbit(entry["lift"]))
            row["canonical"] = timed(row, "orbit_normalization", lambda: canonical_cyclic(entry["lift"], limits=symbolic))
            if row["canonical"]["status"] == "canonical":
                require(row["canonical"]["source"] == key, "canonical source binding differs")
                require(row["canonical"]["canonical_supports"] == row["orbit_oracle"]["canonical_supports"],
                        "canonical result differs from exhaustive small-action oracle")
                groups.setdefault(row["canonical"]["canonical_key"], []).append(key)
            entry["code"] = timed(row, "direct_materialization", lambda: lower(entry["lift"]))
            row["direct"] = timed(row, "direct_assessment", lambda: assess_css(entry["code"], limits=assessment_limits))
            row["oracle_check"] = assessment_check(row["direct"], row["oracle"])
            row["status"] = "checked"
        except Exception as exception:
            error(row, exception)
        rows.append(row)
    store, anchors = InMemoryEvidenceStore(), {}
    for orbit, members in groups.items():
        key, entry = members[0], entries[members[0]]
        row = {"kind": "anchor", "orbit": orbit, "id": key, "members": members, "status": "pending"}
        try:
            code = timed(row, "anchor_materialization", lambda: lower(entry["lift"]))
            value = timed(row, "anchor_assessment", lambda: assess_css(code, limits=assessment_limits))
            row["assessment"] = value
            row["oracle_check"] = assessment_check(value, entry["row"]["oracle"])
            if value["k"]:
                row["publication"] = timed(row, "archive_publication", lambda: publish(
                    Program.from_dict(value["program"]), value["run"], store))
                anchors[orbit] = (key, value, row["publication"]["bundle_id"])
            else:
                anchors[orbit] = (key, value, None)
            row["status"] = "checked"
        except Exception as exception:
            error(row, exception)
        rows.append(row)
    for orbit, members in groups.items():
        if orbit not in anchors:
            continue
        anchor_key, anchor, bundle = anchors[orbit]
        source = entries[anchor_key]
        for key in members[1:]:
            target = entries[key]
            row = {"kind": "relation", "orbit": orbit, "anchor": anchor_key, "target": key, "status": "pending"}
            try:
                comparison = timed(row, "pair_discovery", lambda: compare_cyclic(source["lift"], target["lift"], limits=symbolic))
                row["comparison"] = comparison
                require(comparison["status"] == "matched", "same-key descriptions did not yield an affine action")
                policy = replace(physical, symbolic=replace(symbolic, max_steps=max_steps-comparison["steps"]))
                relation = timed(row, "physical_export", lambda: affine_metric_relation(
                    source["lift"], target["lift"], comparison["action"], limits=policy))
                row["physical_relation"] = relation
                row["physical_policy"] = asdict(policy)
                row["guarantees"] = timed(row, "independent_physical_check", lambda: physical_check(
                    source["code"], target["code"], relation))
                row["lift_comparison_units"] = sum(comparison_units(e["lift"]) for e in (source, target))
                row["map_indices"] = sum(len(s) for matrix in relation["maps"].values() for s in matrix)
                require(anchor["k"] == target["row"]["oracle"]["k"], "orbit changed logical dimension")
                if bundle is None:
                    row["status"] = "checked_zero_logical_relation"
                else:
                    program = timed(row, "archive_reconstruction", lambda: make_distance_reuse_program(
                        store, bundle, anchor["pauli_node"], target["code"], relation))
                    row["program"] = program.to_dict()
                    record = timed(row, "reuse_execution", lambda: execute(program, limits=execution))
                    row["run"] = record
                    inspection = timed(row, "independent_inspection", lambda: inspect_run(program, record))
                    row["inspection"] = inspection
                    require(record["status"] == "completed" and inspection["status"] == "checked", "reuse did not complete")
                    claim, = [c for c in inspection["claims"] if c["node"] == "transported_distance"]
                    wanted = min(s["distance"] for s in target["row"]["oracle"]["sectors"].values())
                    require(claim["sector"] == "pauli" and claim["source"] == presentation_fingerprint(target["code"])
                            and claim["lower_bound"] <= wanted <= claim["upper_bound"], "reused interval misses oracle")
                    if claim["status"] == "exact":
                        require(claim["value"] == wanted, "reused exact value differs from oracle")
                    require(record["ledger"]["used"]["candidates"] == record["ledger"]["used"]["exclusion_steps"]
                            == record["ledger"]["peak_requested"]["basis_bits"] == 0, "reuse ran a forbidden producer")
                    row.update(status="checked_distance_reuse", claim=claim)
            except Exception as exception:
                error(row, exception)
            rows.append(row)
    first = next(iter(entries.values()))
    capped = canonical_cyclic(first["lift"], limits=replace(symbolic, max_steps=0))
    control = {"kind": "capped_control", "result": capped,
               "passed": capped["status"] == "unresolved" and capped["canonical_key"] is None and capped["action"] is None}
    rows.append(control)
    after = {name: protocol.database_state(directory/(name+".sqlite")) for name in before}
    direct = [e["row"]["direct"] for e in entries.values() if e["row"]["status"] == "checked"]
    anchor_values = [value for _, value, _ in anchors.values()]
    summary = {"kind": "summary", "trials": sum(len(e["occurrences"]) for e in entries.values()),
               "descriptions": len(entries), "complete_orbits": len(groups),
               "canonical_statuses": dict(Counter(e["row"].get("canonical", {}).get("status", "failed") for e in entries.values())),
               "positive_descriptions": sum(v["k"] > 0 for v in direct), "zero_logical_descriptions": sum(v["k"] == 0 for v in direct),
               "positive_anchors": sum(v["k"] > 0 for v in anchor_values), "zero_logical_anchors": sum(v["k"] == 0 for v in anchor_values),
               "relation_statuses": dict(Counter(r["status"] for r in rows if r["kind"] == "relation")),
               "direct_work": work_totals(direct), "anchor_work": work_totals(anchor_values),
               "canonical_steps": sum(e["row"].get("canonical", {}).get("steps", 0) for e in entries.values()),
               "pair_discovery_steps": sum(r.get("comparison", {}).get("steps", 0) for r in rows if r["kind"] == "relation"),
               "external_orbit_actions": sum(e["row"].get("orbit_oracle", {}).get("actions", 0) for e in entries.values()),
               "archive_bundles": store.bundle_count, "archive_retained_bytes": store.retained_bytes,
               "original_databases_unchanged": before == after, "database_before": before, "database_after": after,
               "source_stable": runtime_provenance() == runtime,
               "scripts_stable": all(sha256(path.read_bytes()).hexdigest() == hashes[name] for name, path in
                                      (("driver", Path(__file__)), ("m4_protocol", Path(protocol.__file__)))),
               "nanoseconds_by_stage": {stage: sum(r.get("nanoseconds", {}).get(stage, 0) for r in rows)
                                         for stage in sorted({s for r in rows for s in r.get("nanoseconds", {})})}}
    summary["valid_campaign"] = (summary["source_stable"] and summary["scripts_stable"] and before == after and control["passed"]
        and all(r.get("status") != "failed" for r in rows)
        and summary["canonical_statuses"] == {"canonical": len(entries)})
    metadata = {"schema": SCHEMA, "runtime": runtime, "script_hashes": hashes,
                "policies": {"symbolic": asdict(symbolic), "physical": asdict(physical),
                             "assessment": asdict(assessment_limits), "execution": asdict(execution)}}
    for row in rows + [summary]:
        print(json.dumps({**metadata, **row}, sort_keys=True, allow_nan=False))
    return 0 if summary["valid_campaign"] else 2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study-dir", type=Path, default=Path("output/study-audit"))
    parser.add_argument("--max-steps", type=int, default=100_000)
    args = parser.parse_args()
    if not 1 <= args.max_steps <= 1_000_000:
        parser.error("symbolic budget must be in1..1000000; the capped control separately uses zero")
    try:
        return run(args.study_dir, args.max_steps)
    except Exception as exception:
        print(json.dumps({"schema": SCHEMA, "kind": "campaign_error",
                          "error": {"type": type(exception).__name__, "reason": str(exception)[:8192]}}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
