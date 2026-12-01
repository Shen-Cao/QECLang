"""Predeclared small cyclic-study audits; generated databases remain unchanged by audits."""
import argparse
from collections import Counter
from dataclasses import asdict, replace
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
import sqlite3

from qeclang.analysis.certificate_io import presentation_fingerprint
from qeclang.constructions.records import ConstructionLimits, canonical_json, fingerprint, from_dict
from qeclang.experiments.assessment import AssessmentLimits
from qeclang.experiments.study import StudyConfig, run_study
from qeclang.experiments.study_audit import audit_trial
from qeclang.experiments.study_trial import read_trial
from qeclang.provenance import runtime_provenance

SCHEMA = "qeclang.study_audit_campaign.v1"
SEED = 271828
CASES = tuple((f"lift_{lift}_{strategy}", lift, 2, strategy, 6)
              for lift in (3, 5, 7) for strategy in ("random", "mutate")) + (
                  ("monomial_k0", 5, 1, "random", 3),)


def finite_oracle(origin):
    """Independent span closure/support enumeration outside all audit budgets."""
    construction = from_dict(origin["construction"], limits=ConstructionLimits(
        max_factors=1, max_order=7, max_group_size=7, max_rows=1, max_columns=1,
        max_entries=2, max_terms=4, max_exponent=7, max_sites=14))
    if fingerprint(construction) != origin["construction_fingerprint"]:
        raise ValueError("oracle construction identity mismatch")
    code = construction.lower(max_bits=1_000_000, max_blocks=4, max_sites=14)
    spans, rank, closure_work = {}, {}, 0
    for sector, matrix in (("x", code.hx), ("z", code.hz)):
        span = {0}
        for row in matrix.rows:
            closure_work += len(span)
            span |= {word ^ row for word in span}
        spans[sector], rank[sector] = span, len(span).bit_length() - 1
    result = {"kind": "oracle", "construction_fingerprint": fingerprint(construction),
              "construction": origin["construction"], "source": presentation_fingerprint(code),
              "n": code.n, "k": code.n-rank["x"]-rank["z"], "rank_x": rank["x"], "rank_z": rank["z"],
              "span_xor_candidates": closure_work, "sectors": {}}
    for sector, opposite in (("x", code.hz), ("z", code.hx)):
        tested, distance, witness = 0, None, None
        for weight in range(1, code.n + 1):
            for support in combinations(range(code.n), weight):
                tested += 1
                word = sum(1 << site for site in support)
                if word not in spans[sector] and all((word & row).bit_count() % 2 == 0 for row in opposite.rows):
                    distance, witness = weight, hex(word)
                    break
            if distance is not None:
                break
        result["sectors"][sector] = {"status": "no_logicals" if distance is None else "exact",
                                      "distance": distance, "witness": witness, "support_candidates": tested}
    if any((sector["distance"] is None) != (result["k"] == 0) for sector in result["sectors"].values()):
        raise ArithmeticError("finite oracle dimension and full support enumeration disagree")
    return result


def oracle_check(audit, oracle):
    if audit is None or audit.get("assessment") is None:
        return {"status": "unavailable", "checked_intervals": 0, "issues": []}
    assessment, issues, count, joint_count = audit["assessment"], [], 0, 0
    for key in ("source", "n", "k", "rank_x", "rank_z"):
        if assessment.get(key) is not None and assessment[key] != oracle[key]:
            issues.append("checked " + key + " differs from finite oracle")
    expected = {s: oracle["sectors"][s]["distance"] for s in ("x", "z")}
    expected["pauli"] = None if oracle["k"] == 0 else min(expected.values())
    for sector in ("x", "z", "pauli"):
        interval = assessment.get("pauli") if sector == "pauli" else assessment["sectors"][sector]["interval"]
        if interval is not None:
            count += 1
            if expected[sector] is None or not interval["lower_bound"] <= expected[sector] <= interval["upper_bound"]:
                issues.append(sector + " interval excludes finite oracle distance")
            elif interval["status"] == "exact" and not interval["lower_bound"] == interval["upper_bound"] == expected[sector]:
                issues.append(sector + " exact claim disagrees with finite oracle")
    for sector, comparison in (audit.get("comparison") or {}).get("sectors", {}).items():
        joint = comparison.get("joint_checked")
        if joint is not None:
            joint_count += 1
            if expected[sector] is None or not joint[0] <= expected[sector] <= joint[1]:
                issues.append(sector + " joint checked interval excludes finite oracle distance")
    return {"status": "failed" if issues else "compatible", "checked_intervals": count,
            "joint_checked_intervals": joint_count, "issues": issues}


def configuration(lift, terms, strategy):
    return StudyConfig(lift=lift, terms=terms, seed=SEED, strategy=strategy,
                       restart_interval=3, backend="crt", max_trials=6,
                       max_proposal_sites=32, max_degree=32, max_steps=100_000,
                       max_entries=10_000, max_blocks=10_000, max_bits=1_000_000,
                       max_sites=64, max_distance_n=32, max_weight=0, max_candidates=0)


def database_state(path):
    """Hash the main file and any SQLite sidecars without modifying them."""
    result = {}
    for suffix in ("", "-wal", "-shm", "-journal"):
        file = Path(str(path) + suffix)
        if not file.exists():
            continue
        digest, count = sha256(), 0
        with file.open("rb") as stream:
            while chunk := stream.read(65_536):
                count += len(chunk)
                if count > 32_000_000:
                    raise ValueError("campaign database exceeds its 32MB readback cap")
                digest.update(chunk)
        result[suffix or "main"] = {"bytes": count, "sha256": digest.hexdigest()}
    return result


def saved_k_control(original, copy):
    """Create a disposable backup and change one saved parameter claim only."""
    source = sqlite3.connect(original.resolve().as_uri() + "?mode=ro", uri=True)
    destination = sqlite3.connect(copy)
    try:
        source.backup(destination)
        key, raw = destination.execute("""SELECT e.cache_key,e.evaluation_json FROM trials t
            JOIN evaluations e USING(cache_key) WHERE t.trial=0""").fetchone()
        evaluation = json.loads(raw)
        previous = evaluation["parameters"]["k"]
        evaluation["parameters"]["k"] = previous + 1
        destination.execute("UPDATE evaluations SET evaluation_json=? WHERE cache_key=?",
                            (canonical_json(evaluation), key))
        destination.commit()
        return {"field": "parameters.k", "before": previous, "after": previous + 1}
    finally:
        destination.close()
        source.close()


def one_audit(path, trial, limits, *, scenario, arm, control=None):
    row = {"kind": "audit", "scenario": scenario, "trial": trial, "arm": arm,
           "control": control, "limits": asdict(limits)}
    try:
        result = audit_trial(path, trial, limits=limits)
        if type(result) is not dict:
            raise TypeError("audit_trial returned a non-dictionary result")
        json.dumps(result, allow_nan=False)
        row["audit"] = result
        row["error"] = None
    except Exception as error:
        row["audit"] = None
        row["error"] = {"type": type(error).__name__, "reason": str(error)[:8192],
                        "input_refusal": isinstance(error, (KeyError, ValueError))}
    return row


def cohort_summary(rows):
    statuses, sectors = Counter(), Counter()
    exact = strengthened = zero_logical = parameters = 0
    for row in rows:
        audit = row["audit"]
        if audit is None:
            statuses["error"] += 1
            continue
        statuses[audit.get("status", "missing_status")] += 1
        checked = audit.get("assessment") or {}
        saved = audit.get("stored") or {}
        parameters += type(checked.get("n")) is int and type(checked.get("k")) is int
        zero_logical += checked.get("k") == 0
        comparison = audit.get("comparison") or {}
        for sector in ("x", "z"):
            sectors[(comparison.get("sectors") or {}).get(sector, {}).get("status", "unavailable")] += 1
            interval = ((checked.get("sectors") or {}).get(sector) or {}).get("interval")
            prior = saved.get("distance_" + sector)
            exact += bool(interval and interval.get("status") == "exact")
            if interval and prior and all(type(prior.get(key)) is int for key in ("lower_bound", "upper_bound")):
                old = prior["lower_bound"], prior["upper_bound"]
                new = interval["lower_bound"], interval["upper_bound"]
                strengthened += new[0] >= old[0] and new[1] <= old[1] and new != old
    return {"trials": len(rows), "audit_statuses": dict(statuses), "sector_comparisons": dict(sectors),
            "parameter_checks_available": parameters, "checked_zero_logical_cases": zero_logical,
            "checked_exact_sectors": exact, "numerically_strengthened_sector_intervals": strengthened}


def run_campaign(directory, normal):
    directory.mkdir(parents=True, exist_ok=False)
    policies = {"ordinary": normal, "zero_exclusion": replace(normal, max_exclusion_steps=0)}
    runtime = runtime_provenance()
    script_hash = sha256(Path(__file__).read_bytes()).hexdigest()
    plan = [{"id": name, "target_trials": trials,
             "configuration": asdict(configuration(lift, terms, strategy))}
            for name, lift, terms, strategy, trials in CASES]
    metadata = {"schema": SCHEMA, "runtime": runtime, "script_sha256": script_hash,
                "plan": plan, "audit_policies": {key: asdict(value) for key, value in policies.items()}}
    (directory / "campaign.json").write_text(json.dumps(metadata, sort_keys=True, allow_nan=False) + "\n")
    rows, paths, before, oracles = [], {}, {}, {}
    for item in plan:
        path = directory / (item["id"] + ".sqlite")
        try:
            generated = run_study(path, StudyConfig(**item["configuration"]), target_trials=item["target_trials"])
            paths[item["id"]] = path
            before[item["id"]] = database_state(path)
            rows.append({"kind": "generation", "scenario": item["id"], "trials": generated.trials,
                         "unique_evaluations": generated.unique_evaluations, "cache_hits": generated.cache_hits})
        except Exception as error:
            rows.append({"kind": "generation_error", "scenario": item["id"],
                         "error": {"type": type(error).__name__, "reason": str(error)[:8192]}})
    for item in plan:
        if item["id"] not in paths:
            continue
        for trial in range(item["target_trials"]):
            oracle = None
            try:
                origin, _ = read_trial(paths[item["id"]], trial, max_bytes=4_000_000)
                key = origin["construction_fingerprint"]
                if key not in oracles:
                    oracles[key] = finite_oracle(origin)
                    rows.append(oracles[key])
                oracle = oracles[key]
            except Exception as error:
                rows.append({"kind": "oracle_error", "scenario": item["id"], "trial": trial,
                             "error": {"type": type(error).__name__, "reason": str(error)[:8192]}})
            for arm, policy in policies.items():
                row = one_audit(paths[item["id"]], trial, policy, scenario=item["id"], arm=arm)
                row["oracle_id"] = oracle["construction_fingerprint"] if oracle else None
                row["oracle_check"] = oracle_check(row["audit"], oracle) if oracle else None
                rows.append(row)
    if "monomial_k0" in paths:
        copied = directory / "control_false_k.sqlite"
        try:
            mutation = saved_k_control(paths["monomial_k0"], copied)
            row = one_audit(copied, 0, normal, scenario="monomial_k0_copy", arm="ordinary", control="false_k")
            row["injected_change"] = mutation
            origin, _ = read_trial(copied, 0, max_bytes=4_000_000)
            row["oracle_id"] = origin["construction_fingerprint"]
            row["oracle_check"] = oracle_check(row["audit"], oracles[row["oracle_id"]])
            rows.append(row)
            rows.append(one_audit(copied, 999, normal, scenario="monomial_k0_copy", arm="ordinary",
                                  control="missing_trial"))
        except Exception as error:
            rows.append({"kind": "control_setup_error", "error": {"type": type(error).__name__,
                                                                   "reason": str(error)[:8192]}})
    after = {}
    for name, path in paths.items():
        try:
            after[name] = database_state(path)
        except Exception as error:
            after[name] = {"error": {"type": type(error).__name__, "reason": str(error)[:8192]}}
    ordinary = [row for row in rows if row["kind"] == "audit" and row["control"] is None]
    controls = [row for row in rows if row["kind"] == "audit" and row["control"] is not None]
    groups = {item["id"]: {arm: cohort_summary([row for row in ordinary if row["scenario"] == item["id"]
                                              and row["arm"] == arm]) for arm in policies} for item in plan}
    control_ok = {row["control"]: (row["audit"] is not None and row["audit"].get("status") == "contradiction"
                                   if row["control"] == "false_k" else row["error"] is not None
                                   and row["error"]["input_refusal"]) for row in controls}
    source_stable = runtime_provenance() == runtime and sha256(Path(__file__).read_bytes()).hexdigest() == script_hash
    unexpected = (any(row["kind"].endswith("error") for row in rows)
                  or any(row["error"] is not None or row["audit"].get("status") not in ("consistent", "unresolved")
                         or row["oracle_check"] is None or row["oracle_check"]["status"] == "failed"
                         for row in ordinary))
    result = {"kind": "summary", "groups": groups,
              "totals": {arm: cohort_summary([row for row in ordinary if row["arm"] == arm]) for arm in policies},
              "controls": control_ok, "database_before": before, "database_after": after,
              "independent_oracle_constructions": len(oracles),
              "independent_oracle_support_candidates": sum(s["support_candidates"] for o in oracles.values()
                                                            for s in o["sectors"].values()),
              "original_databases_unchanged": before == after, "source_stable": source_stable,
              "unexpected_outcomes": unexpected,
              "valid_campaign": not unexpected and before == after and source_stable
                  and control_ok == {"false_k": True, "missing_trial": True}}
    for row in rows + [result]:
        print(json.dumps({"schema": SCHEMA, "runtime": runtime, "script_sha256": script_hash, **row},
                         sort_keys=True, allow_nan=False))
    return 0 if result["valid_campaign"] else 2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("output/study-audit"),
                        help="new directory for this fixed campaign; existing directories are refused")
    parser.add_argument("--max-exclusion-steps", type=int, default=100_000)
    args = parser.parse_args()
    if not 1 <= args.max_exclusion_steps <= 1_000_000:
        parser.error("ordinary exclusion budget must be in1..1000000; the separate zero-budget arm is fixed")
    try:
        return run_campaign(args.output_dir, replace(AssessmentLimits(), max_exclusion_steps=args.max_exclusion_steps))
    except Exception as error:
        print(json.dumps({"schema": SCHEMA, "kind": "campaign_error",
                          "error": {"type": type(error).__name__, "reason": str(error)[:8192]}}, allow_nan=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
