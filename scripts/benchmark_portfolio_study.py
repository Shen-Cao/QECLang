"""Matched-budget cyclic mutation studies with separate final-incumbent measurements."""
import argparse
from collections import Counter
from dataclasses import asdict, replace
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter_ns

from portfolio_study.observations import (
    READ_BYTES, REASSESS, distance_change, measured, observations, reassess, require, totals,
)
from qeclang.experiments.cyclic_portfolio import DEFAULT_INSPECTION, CyclicPortfolioLimits, PhysicalLimits
from qeclang.experiments.portfolio_study import (
    PortfolioReplayLimits, PortfolioStudyConfig, audit_portfolio_study, run_portfolio_study,
)
from qeclang.provenance import runtime_provenance


SCHEMA = "qeclang.portfolio_study_campaign.v1"
STREAMS = tuple((order, seed) for order in (25, 27) for seed in (32452843, 49979687))
SMOKE = ((7, 11),)
TRIALS = 12
AUTO = CyclicPortfolioLimits(max_steps=120_000,
                             physical=PhysicalLimits(regions=2, max_region_candidates=127, seed=104729))
ARMS = {"automated": AUTO, "physical": replace(AUTO, max_layer_steps=0, max_probes=0, max_orbit_work=0),
        "symbolic": replace(AUTO, physical=replace(AUTO.physical, max_axis=0))}
AUDIT = PortfolioReplayLimits(max_trials=TRIALS, max_evaluations=8)


def policy(order, seed, arm):
    return PortfolioStudyConfig(order, 4, seed=seed, strategy="mutate", restart_interval=5, identity="affine",
                                max_trials=TRIALS, max_evaluations=8, max_total_steps=400_000, portfolio=ARMS[arm])


def study(root, order, seed, arm):
    config = policy(order, seed, arm)
    path = root / f"l{order}_{seed}_{arm}.sqlite"
    row = {"kind": "arm", "order": order, "seed": seed, "arm": arm, "status": "error",
           "database": path.name, "configuration": asdict(config)}
    try:
        require(not path.exists(), "refusing to reuse an existing study")
        start = perf_counter_ns()
        prefix = row["prefix"] = run_portfolio_study(path, config, target_trials=TRIALS//2)
        require(prefix["trials"] == TRIALS//2, "failed to reach the committed prefix")
        summary = row["summary"] = run_portfolio_study(path, config, target_trials=TRIALS)
        row["search_ns"] = perf_counter_ns() - start
        require(summary["trials"] == TRIALS and summary["evaluations"] <= config.max_evaluations and
                summary["production_steps"] <= config.max_total_steps, "search stopped early or exceeded its limits")
        start = perf_counter_ns()
        audit = row["audit"] = audit_portfolio_study(path, limits=AUDIT)
        row["audit_ns"] = perf_counter_ns() - start
        require(audit["status"] == "checked", "trajectory audit failed: " + str(audit["reason"]))
        require(audit["verified_trials"] == TRIALS and audit["verified_evaluations"] == summary["evaluations"] and
                audit["reader_usage"]["historical_production_steps"] == summary["production_steps"],
                "audit coverage or historical costs differ")
        row.update(observations(path, config, summary, audit))
        row["status"] = "checked"
    except Exception as exc:
        row["reason"] = f"{type(exc).__name__}: {exc}"[:4096]
    return row


def compare(order, seed, rows, assessments):
    row = {"kind": "comparison", "order": order, "seed": seed, "status": "error", "controls": {}}
    try:
        require(all(r["status"] == "checked" for r in rows.values()), "one or more arms failed")
        winners = row["winners"] = {a: measured(r["winner"], assessments) for a, r in rows.items()}
        auto = winners["automated"]
        for arm in ("physical", "symbolic"):
            pairs = list(zip(rows["automated"]["trials"], rows[arm]["trials"], strict=True))
            require(all(x["proposal"]["rng_seed_sha256"] == y["proposal"]["rng_seed_sha256"] and
                        (i % 5 or x["raw_fingerprint"] == y["raw_fingerprint"])
                        for i, (x, y) in enumerate(pairs)), "restart or random streams differ")
            control = winners[arm]
            outcome, delta = distance_change(auto, control)
            result = row["controls"][arm] = {
                "automated_distance": outcome, "distance_delta": delta,
                "different_proposals": sum(x["raw_fingerprint"] != y["raw_fingerprint"] for x, y in pairs),
                "different_parent_trials": sum(x["proposal"]["parent_trial"] != y["proposal"]["parent_trial"]
                                               for x, y in pairs),
            }
            if auto and control:
                result.update(same_representative=auto["source"] == control["source"],
                              k_delta=auto["k"]-control["k"],
                              selected_lower_delta=auto["interval"][0]-control["interval"][0])
        row["status"] = "checked"
    except Exception as exc:
        row["reason"] = f"{type(exc).__name__}: {exc}"[:4096]
    return row


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True, help="fresh directory for generated SQLite studies")
    parser.add_argument("--smoke", action="store_true", help="use only the small development stream")
    args = parser.parse_args(argv)
    try:
        args.output_dir.mkdir(parents=True, exist_ok=False)
    except FileExistsError:
        parser.error("--output-dir must be a fresh directory")
    streams = SMOKE if args.smoke else STREAMS
    root = Path(__file__).resolve().parent
    files = ("benchmark_portfolio_study.py", "portfolio_study/observations.py", "checked_study_oracle.py")

    def hashes():
        return {name: sha256((root/name).read_bytes()).hexdigest() for name in files}

    runtime, scripts = runtime_provenance(), hashes()
    failures = []

    def emit(row):
        print(json.dumps({"schema": SCHEMA, "runtime": runtime, "scripts": scripts, **row},
                         sort_keys=True, allow_nan=False), flush=True)
        if row.get("status") == "error":
            failures.append({k: row.get(k) for k in ("kind", "order", "seed", "arm", "source", "reason")})

    emit({"kind": "protocol", "cohort": "smoke" if args.smoke else "held_out", "streams": streams,
          "arm_policies": [{"arm": arm, "config": asdict(policy(*stream, arm))}
                           for stream in streams for arm in ARMS],
          "resume_after": TRIALS//2, "trial_read_bytes": READ_BYTES, "audit_limits": asdict(AUDIT),
          "reassessment": asdict(REASSESS), "reassessment_reader": asdict(DEFAULT_INSPECTION)})
    studies, winners = {}, {}
    for order, seed in streams:
        rows = studies[order, seed] = {}
        for arm in ARMS:
            row = rows[arm] = study(args.output_dir, order, seed, arm)
            emit(row)
            if row.get("winner"):
                winners[row["winner"]["source"]] = row["winner"]

    # Each distinct final representative receives one fresh assessment after selection is complete.
    assessments = {}
    for source, winner in winners.items():
        assessments[source] = reassess(winner)
        emit(assessments[source])
    outcomes = {arm: Counter() for arm in ("physical", "symbolic")}
    for stream, rows in studies.items():
        comparison = compare(*stream, rows, assessments)
        emit(comparison)
        for arm, result in comparison["controls"].items():
            outcomes[arm][result["automated_distance"]] += 1
    stable = scripts == hashes() and runtime == runtime_provenance()
    valid = stable and not failures and all(sum(c.values()) == len(streams) for c in outcomes.values())
    emit({"kind": "summary", "failed": failures, "source_stable": stable, "distinct_winners": len(winners),
          "reassessment_statuses": Counter(r["result"]["status"] if r["status"] == "checked" else r["status"]
                                           for r in assessments.values()),
          "arm_totals": {arm: totals(rows[arm] for rows in studies.values()) for arm in ARMS},
          "automated_distance_vs": outcomes, "valid_campaign": valid})
    return 0 if valid else 2


if __name__ == "__main__":
    raise SystemExit(main())
