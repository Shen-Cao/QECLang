"""Matched finite budgets for random and mutating searches over two-term cyclic seeds."""
import argparse
from dataclasses import asdict, replace
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter_ns

import checked_study_oracle as oracle
from qeclang.constructions.cyclic_affine import AffineLimits
from qeclang.constructions.records import digest
from qeclang.experiments.assessment import AssessmentLimits
from qeclang.experiments.checked_study import (
    CheckedStudyConfig, read_checked_study, read_checked_trial, run_checked_study,
)
from qeclang.experiments.checked_study_audit import StudyReplayLimits, audit_checked_study
from qeclang.provenance import runtime_provenance

SCHEMA = "qeclang.checked_study_campaign.v1"
READ_BYTES = 4_000_000
REPLAY = StudyReplayLimits(max_trials=12, max_evaluations=6, max_input_bytes=READ_BYTES,
                          max_proposal_sites=156)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def policy(order, strategy, identity):
    return CheckedStudyConfig(lift=order, terms=2, seed=104729, strategy=strategy, identity=identity,
                              restart_interval=5, max_trials=12, max_evaluations=6,
                              max_total_exclusion_steps=60_000,
                              assessment=AssessmentLimits(max_axis=26, max_exclusion_steps=20_000),
                              affine=AffineLimits(max_order=13, max_terms=8, max_steps=20_000))


def controls():
    base = replace(policy(5, "random", "description"), max_trials=1)
    return {
        "no_logicals": replace(base, terms=1),
        "normalization_refused": replace(base, identity="affine", affine=replace(base.affine, max_steps=0)),
        "action_refused": replace(base, identity="affine", affine=replace(base.affine, max_terms=4)),
        "zero_total_exclusion": replace(base, max_total_exclusion_steps=0),
        "zero_evaluations": replace(base, max_evaluations=0),
        "rank_refused": replace(base, assessment=replace(base.assessment, max_rank_bits=0)),
    }


def trial_row(stored, config, prior, oracle_cache):
    proposal = stored["proposal"]
    raw = [proposal["a_support"], proposal["b_support"]]
    normalized = oracle.affine_minimum(config.lift, raw)
    i = stored["trial"]
    parent = proposal["parent_trial"]
    eligible = [r for r in prior if r["first_trial"] == r["trial"] and r["objective"] is not None]
    if config.strategy == "mutate" and i % config.restart_interval and eligible:
        def priority(r):
            k, lower, weight, degree = r["objective"]
            return lower, k, weight, degree, -r["trial"]
        best = max(eligible, key=priority)
        require(parent == best["trial"], "proposal selected a different parent from the scored history")
        differences = [len(set(a) ^ set(b)) for a, b in zip(raw, best["representative_supports"])]
        require(sorted(differences) == [0, 2], "mutation does not replace one term of the selected representative")
    else:
        require(parent is None, "unconditional proposal unexpectedly used a parent")
    manifest, score = stored["representative"], stored["score"]
    rep = None
    if manifest is not None:
        order, rep = oracle.representative_supports(manifest)
        require(order == config.lift and rep == (normalized if config.identity == "affine" else raw),
                "representative supports differ from the independent normalization")
    objective = pauli = check = fresh_oracle = oracle_pauli = score_digest = None
    if score is not None:
        objective, pauli = score["objective"], score.get("pauli")
        score_digest = digest(score)
        if stored["first_trial"] != i:
            require(score_digest == prior[stored["first_trial"]]["score_digest"], "cache hit changed retained score")
        through = min(5, pauli["upper_bound"]) if pauli is not None else 5
        key = (config.lift, tuple(map(tuple, rep)), through)
        if key not in oracle_cache:
            fresh_oracle = oracle.finite_distance(manifest, through=through)
            oracle_cache[key] = fresh_oracle
        check = oracle.check_score(score, oracle_cache[key])
        oracle_pauli = oracle_cache[key]["pauli"]
    return {"trial": i, "raw_supports": raw, "raw_fingerprint": stored["raw_fingerprint"],
            "raw_affine_minimum": normalized, "proposal": proposal, "first_trial": stored["first_trial"],
            "trial_status": stored["trial_status"], "exact_repeat": stored["exact_repeat"],
            "representative_supports": rep, "representative_fingerprint": stored["representative_fingerprint"],
            "identity": stored["identity"], "evaluation_status": score["status"] if score else None,
            "stage": score["stage"] if score else None, "reason": score["reason"] if score else None,
            "effective_exclusion_allowance": stored["effective_exclusion_steps"],
            "exclusion_steps": score["exclusion_steps"] if score else None, "pauli": pauli,
            "objective": objective, "score_digest": score_digest,
            "oracle_check": check, "oracle_pauli": oracle_pauli, "new_oracle": fresh_oracle}


def study(name, path, config, cache, *, split=True):
    row = {"kind": "study", "name": name, "configuration": asdict(config), "trials": [], "status": "error"}
    try:
        start = perf_counter_ns()
        if split and config.max_trials > 1:
            prefix = run_checked_study(path, config, target_trials=config.max_trials // 2)
            row["prefix_trials"] = prefix["trials"]
            require(prefix["trials"] == config.max_trials // 2, "failed to reach committed prefix")
        summary = run_checked_study(path, config, target_trials=config.max_trials)
        row["search_ns"] = perf_counter_ns() - start
        row["summary"] = summary
        snapshot = read_checked_study(path)
        for key in ("trials", "evaluations", "exclusion_steps", "pareto", "trial_statuses", "stored_bytes"):
            require(summary[key] == snapshot[key], "readback differs from committed summary: " + key)
        require(summary["trials"] == config.max_trials and summary["evaluations"] <= config.max_evaluations
                and summary["exclusion_steps"] <= config.max_total_exclusion_steps, "study budget mismatch")
        start = perf_counter_ns()
        row["trajectory"] = audit_checked_study(path, limits=REPLAY)
        require(row["trajectory"]["status"] == "checked", "trajectory audit: " + str(row["trajectory"]["reason"]))
        row["trajectory_replay_ns"] = perf_counter_ns() - start
        start = perf_counter_ns()
        for i in range(summary["trials"]):
            stored = read_checked_trial(path, i, max_bytes=READ_BYTES)
            row["trials"].append(trial_row(stored, config, row["trials"], cache))
        row["read_and_oracle_ns"] = perf_counter_ns() - start
        fresh = [r for r in row["trials"] if r["first_trial"] == r["trial"]]
        require(len(fresh) == summary["evaluations"]
                and sum(r["exclusion_steps"] for r in fresh) == summary["exclusion_steps"],
                "fresh scores do not reproduce budget ledger")
        front = {r["first_trial"] for r in summary["pareto"]}
        eligible = [r for r in fresh if r["objective"] is not None]
        expected = {r["trial"] for r in eligible if not any(
            all(a >= b for a, b in zip(s["objective"], r["objective"])) and s["objective"] != r["objective"]
            for s in eligible)}
        require(front == expected, "Pareto set differs from the eligible representative objectives")
        row["raw_orbits"] = len({tuple(map(tuple, r["raw_affine_minimum"])) for r in row["trials"]})
        row["best_lower_bound"] = max((r["objective"][1] for r in eligible), default=None)
        row["status"] = "checked"
    except Exception as error:
        row["error"] = {"type": type(error).__name__, "reason": str(error)[:4096]}
    return row


def check_control(name, row):
    require(row["status"] == "checked", f"control {name} failed to run")
    t, = row["trials"]
    if name == "no_logicals":
        require(t["oracle_check"] == "no_logicals" and t["objective"] is None, "k=0 control scored")
    elif name in ("normalization_refused", "action_refused"):
        require(t["trial_status"] == "identity_refused" and t["representative_supports"] is None,
                "refused normalization or action check produced a representative")
        require((t["identity"]["canonical_steps"] == 0) == (name == "normalization_refused"),
                "refusal occurred at the wrong normalization stage")
    elif name == "zero_total_exclusion":
        require(t["exclusion_steps"] == 0 and t["pauli"]["lower_bound"] == 1,
                "zero-step exclusion did not yield the checked witness-only bound")
    elif name == "zero_evaluations":
        require(row["summary"]["evaluations"] == 0 and t["trial_status"] == "evaluation_limit",
                "zero assessment cap admitted a score")
    elif name == "rank_refused":
        require(t["oracle_check"] == "unscored" and t["objective"] is None, "refused rank acquired a score")


def compare(rows):
    matches = []
    for order in (11, 13):
        for strategy in ("random", "mutate"):
            arms = [rows[f"l{order}_{strategy}_{identity}"]["trials"] for identity in ("description", "affine")]
            require(all(any(t["objective"] is not None for t in arm) for arm in arms),
                    "ordinary arm has no eligible representative")
            equal = sum(a["raw_supports"] == b["raw_supports"] for a, b in zip(*arms, strict=True))
            same_parent = sum(a["proposal"]["parent_trial"] == b["proposal"]["parent_trial"]
                              for a, b in zip(*arms, strict=True))
            if strategy == "random":
                require(equal == 12, "random arms did not receive the same raw supports")
            matches.append({"order": order, "strategy": strategy, "identical_raw_proposals": equal,
                            "identical_parent_indices": same_parent})
    for name in controls():
        check_control(name, rows[name])
    for a, b in zip(rows["l13_mutate_affine"]["trials"], rows["uninterrupted"]["trials"], strict=True):
        require({k: v for k, v in a.items() if k != "new_oracle"}
                == {k: v for k, v in b.items() if k != "new_oracle"}, "resume changed trial semantics")
    require(rows["l13_mutate_affine"]["summary"] == rows["uninterrupted"]["summary"],
            "resume changed final ledger or Pareto frontier")
    return matches


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True, help="fresh directory for generated SQLite databases")
    args = parser.parse_args(argv)
    args.output_dir.mkdir(parents=True, exist_ok=False)
    runtime = runtime_provenance()
    paths = (Path(__file__), Path(oracle.__file__))

    def hashes():
        return {p.name: sha256(p.read_bytes()).hexdigest() for p in paths}

    scripts = hashes()

    def emit(row):
        print(json.dumps({"schema": SCHEMA, "runtime": runtime, "scripts": scripts, **row},
                         sort_keys=True, allow_nan=False), flush=True)

    cases = {f"l{order}_{strategy}_{identity}": policy(order, strategy, identity)
             for order in (11, 13) for strategy in ("random", "mutate") for identity in ("description", "affine")}
    cases.update(controls(), uninterrupted=cases["l13_mutate_affine"])
    emit({"kind": "protocol", "cases": {name: asdict(config) for name, config in cases.items()},
          "oracle_max_weight": 5, "oracle_candidates_per_sector": 100_000, "trial_read_bytes": READ_BYTES,
          "trajectory_replay_limits": asdict(REPLAY)})
    rows, cache = {}, {}
    for name, config in cases.items():
        rows[name] = study(name, args.output_dir / (name + ".sqlite"), config, cache, split=name != "uninterrupted")
        emit(rows[name])
    final = {"kind": "summary", "failed_studies": [k for k, r in rows.items() if r["status"] != "checked"],
             "source_stable": runtime == runtime_provenance() and scripts == hashes(), "oracle_count": len(cache)}
    try:
        require(not final["failed_studies"], "one or more studies failed")
        final["matched_arms"] = compare(rows)
        final["valid_campaign"] = final["source_stable"]
    except Exception as error:
        final.update(valid_campaign=False, error={"type": type(error).__name__, "reason": str(error)[:4096]})
    emit(final)
    return 0 if final["valid_campaign"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
