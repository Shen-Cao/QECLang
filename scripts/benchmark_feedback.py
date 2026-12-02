"""Matched-budget live parent selection on fixed held-out cyclic mutation streams."""
import argparse
from dataclasses import asdict, replace
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter_ns

from benchmark_checked_study import policy as checked_policy
import checked_study_oracle
import feedback_oracle
from qeclang.constructions.records import digest
from qeclang.experiments.feedback_study import FeedbackPolicy, read_feedback_event, read_feedback_study, run_feedback_study
from qeclang.experiments.refinement_decision import ContenderLimits
from qeclang.provenance import runtime_provenance

SCHEMA = "qeclang.feedback_search_campaign.v1"
HOLDOUTS = tuple((order, seed) for order in (17, 19) for seed in (104723, 130363))
KNOWN = (13, 104729)
MODES = ("earliest", "refine_ties")
READ_BYTES = 6_000_000


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def configuration(order, seed, mode, *, zero=False):
    base = checked_policy(order, "mutate", "affine")
    study = replace(base, seed=seed, affine=replace(base.affine, max_order=19),
                    assessment=replace(base.assessment, max_axis=38))
    cap = 0 if zero else 25_000
    contender = ContenderLimits(max_calls=2, max_exclusion_steps=cap, assessment=replace(
        study.assessment, exclusion_through=5, max_exclusion_steps=25_000))
    feedback = FeedbackPolicy(mode=mode, contender=contender, max_comparisons=3,
                              max_receipt_bytes=1_000_000, max_total_receipt_bytes=3_000_000)
    return study, feedback


def interval(claim):
    return [claim["lower_bound"], claim["upper_bound"]]


def add_interval(known, key, bound, observation):
    require(observation[0] <= bound[1] and (observation[1] >= bound[0]),
            "checked interval excludes the independent physical-support interval")
    prev = known.get(key, bound)
    new = [max(prev[0], bound[0]), min(prev[1], bound[1])]
    require(new[0] <= new[1], "two checked intervals on the same representative contradict each other")
    known[key] = new


def baseline_parent(fresh):
    eligible = [row for row in fresh.values() if row["objective"] is not None]
    if not eligible:
        return None

    def priority(row):
        k, lo, nw, nd = row["objective"]
        return lo, k, nw, nd, -row["trial"]
    return max(eligible, key=priority)["trial"]


def observations(path, count, oracle_cache, mode):
    history, fresh, known, by_rep = [], {}, {}, {}
    previous_winner = None
    for i in range(count):
        read = read_feedback_event(path, i, max_bytes=READ_BYTES)
        trial, event = read["trial"], read["event"]
        proposal, first, score = trial["proposal"], trial["first_trial"], trial["score"]
        rep = trial["representative_fingerprint"]
        raw = [proposal["a_support"], proposal["b_support"]]
        if trial["representative"] is not None:
            order, pair = feedback_oracle.supports(trial["representative"])
            require(list(map(list, pair)) == checked_study_oracle.affine_minimum(order, raw),
                    "recorded representative differs from literal unit/translation minimization")
        old_parent = baseline_parent(fresh)
        require(event["incumbent_before"] == previous_winner, "recorded winner continuity failed")
        parent = proposal["parent_trial"]
        if parent is not None:
            require(parent == previous_winner, "mutation did not use the recorded live incumbent")
        receipt = event["receipt"]
        row = {"trial": i, "raw_supports": raw,
               "raw": trial["raw_fingerprint"], "first_trial": first, "representative": rep,
               "objective": score["objective"] if score else None, "assessment_status": score["status"] if score else None,
               "initial": interval(score["pauli"]) if score and score["pauli"] else None,
               "fresh_steps": score["exclusion_steps"] if score and first == i else 0,
               "score_digest": digest(score) if score else None, "parent": parent,
               "parent_representative": None if parent is None else fresh[parent]["representative"],
               "legacy_parent_on_this_history": old_parent, "proposal": proposal,
               "trial_status": trial["trial_status"], "exact_repeat": trial["exact_repeat"],
               "affine_steps": trial["identity"]["canonical_steps"] + trial["identity"]["verification_steps"],
               "event": {k: v for k, v in event.items() if k != "receipt"}}
        if score is not None:
            if first == i:
                fresh[i] = row
            else:
                require(row["score_digest"] == fresh[first]["score_digest"], "cache hit changed the original score")
            if score["status"] == "scored":
                manifest = trial["representative"]
                key = feedback_oracle.supports(manifest)
                if key not in oracle_cache:
                    oracle_cache[key] = feedback_oracle.literal_distance(manifest)
                literal = oracle_cache[key]
                by_rep[rep] = literal["pauli"]
                require(literal["k"] == score["k"], "checked dimension differs from literal rank")
                add_interval(known, rep, row["initial"], literal["pauli"])
                row["representative_supports"] = key[1]
                row["oracle"] = literal
        if receipt is not None and receipt["status"] == "checked":
            row["comparison_intervals"] = {}
            for arm, subject in receipt["subjects"].items():
                key = subject["representative_fingerprint"]
                bound = interval(subject["final"])
                add_interval(known, key, bound, by_rep[key])
                row["comparison_intervals"][arm] = {"representative": key, "final": bound}
            row["comparison_usage"] = receipt["usage"]
        previous_winner = event["winner_after"]
        if mode == "earliest":
            require(previous_winner == baseline_parent(fresh), "baseline winner differs from earliest tied objective")
        if previous_winner is not None:
            winner = fresh[previous_winner]["representative"]
            row.update(winner=winner, winner_checked=known[winner].copy(), winner_oracle=by_rep[winner])
        history.append(row)
    best_checked = [max(v[i] for v in known.values()) for i in (0, 1)] if known else None
    best_oracle = [max(v[i] for v in by_rep.values()) for i in (0, 1)] if by_rep else None
    return history, best_checked, best_oracle


def arm(directory, name, order, seed, mode, cache, *, zero=False, split=True):
    from qeclang.experiments.feedback_audit import FeedbackReplayLimits, audit_feedback_study
    config, policy = configuration(order, seed, mode, zero=zero)
    row = {"kind": "arm", "name": name, "order": order, "seed": seed, "mode": mode, "status": "error",
           "config": asdict(config), "policy": asdict(policy)}
    path = directory / (name + ".sqlite")
    try:
        start = perf_counter_ns()
        if split:
            prefix = run_feedback_study(path, config, policy=policy, target_trials=6)
            require(prefix["trials"] == 6, "study missed its committed prefix")
        summary = run_feedback_study(path, config, policy=policy, target_trials=12)
        row["search_ns"] = perf_counter_ns() - start
        row["summary"] = summary
        snapshot = read_feedback_study(path)
        for field in ("trials", "evaluations", "assessment_steps", "comparison_steps", "winner_trial", "receipt_bytes"):
            require(summary[field] == snapshot[field], "snapshot disagrees with the completed search")
        require(summary["trials"] == 12 and summary["evaluations"] <= 6 and summary["comparisons"] <= 3
                and summary["total_exclusion_steps"] <= 60_000, "run exceeded fixed cohort ceilings")
        start = perf_counter_ns()
        row["audit"] = audit_feedback_study(path, limits=FeedbackReplayLimits(
            max_trials=12, max_evaluations=6, max_comparisons=3, max_input_bytes=32_000_000))
        row["audit_ns"] = perf_counter_ns() - start
        require(row["audit"]["status"] == "checked", "independent trajectory audit: " + str(row["audit"]["reason"]))
        start = perf_counter_ns()
        trials, best_checked, best_oracle = observations(path, 12, cache, mode)
        row.update(trials=trials, best_checked=best_checked, best_oracle=best_oracle,
                   observation_ns=perf_counter_ns() - start)
        require(sum(t["fresh_steps"] for t in trials) == summary["assessment_steps"]
                and sum(t["event"]["steps"] for t in trials) == summary["comparison_steps"],
                "individual trials do not reconcile with producer spending")
        require(summary["winner_trial"] == trials[-1]["event"]["winner_after"], "incorrect final winner")
        row["status"] = "checked"
    except Exception as exc:
        row["error"] = {"type": type(exc).__name__, "reason": str(exc)[:4096]}
    return row


def compare(left, right):
    pairs = list(zip(left["trials"], right["trials"], strict=True))
    earliest, feedback = pairs[-1][0]["winner_oracle"], pairs[-1][1]["winner_oracle"]
    same = pairs[-1][0]["winner"] == pairs[-1][1]["winner"]
    if same:
        outcome = "equal"
    elif feedback[0] > earliest[1]:
        outcome = "feedback_better"
    elif earliest[0] > feedback[1]:
        outcome = "earliest_better"
    elif feedback[0] == feedback[1] == earliest[0] == earliest[1]:
        outcome = "equal"
    else:
        outcome = "unresolved"
    return {"order": left["order"], "seed": left["seed"], "outcome": outcome, "same_winner_representative": same,
            "different_proposals": sum(a["raw_supports"] != b["raw_supports"] for a, b in pairs),
            "different_parent_representatives": sum(a["parent_representative"] != b["parent_representative"] for a, b in pairs),
            "feedback_mutations_using_nonlegacy_parent": sum(b["parent"] is not None and
                b["parent"] != b["legacy_parent_on_this_history"] for _, b in pairs)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True, help="fresh directory for the feedback SQLite files")
    args = parser.parse_args(argv)
    args.output_dir.mkdir(parents=True, exist_ok=False)
    runtime = runtime_provenance()
    paths = (Path(__file__), Path(feedback_oracle.__file__), Path(checked_study_oracle.__file__),
             Path(__file__).with_name("benchmark_checked_study.py"))

    def hashes():
        return {p.name: sha256(p.read_bytes()).hexdigest() for p in paths}

    scripts = hashes()

    def emit(row):
        print(json.dumps({"schema": SCHEMA, "runtime": runtime, "scripts": scripts, **row},
                         allow_nan=False, sort_keys=True), flush=True)

    emit({"kind": "protocol", "holdouts": HOLDOUTS, "mechanism_case": KNOWN, "trials": 12, "prefix": 6,
          "oracle": {"max_weight": feedback_oracle.MAX_WEIGHT, "candidates_per_sector": feedback_oracle.MAX_CANDIDATES,
                     "span_elements_per_sector": feedback_oracle.MAX_SPAN}})
    rows, cache = {}, {}
    for order, seed in (*HOLDOUTS, KNOWN):
        for mode in MODES:
            name = f"l{order}_{seed}_{mode}"
            rows[order, seed, mode] = arm(args.output_dir, name, order, seed, mode, cache)
            emit(rows[order, seed, mode])
    zero = arm(args.output_dir, "zero_pair_steps", *KNOWN, "refine_ties", cache, zero=True)
    repeat = arm(args.output_dir, "uninterrupted", 19, 130363, "refine_ties", cache, split=False)
    emit(zero)
    emit(repeat)
    final = {"kind": "summary", "failed_arms": [r["name"] for r in (*rows.values(), zero, repeat) if r["status"] != "checked"],
             "source_stable": hashes() == scripts and runtime == runtime_provenance(), "oracle_representatives": len(cache)}
    try:
        require(not final["failed_arms"], "one or more study arms failed")
        final["holdout_comparisons"] = [compare(*(rows[order, seed, mode] for mode in MODES)) for order, seed in HOLDOUTS]
        original = rows[19, 130363, "refine_ties"]
        require(repeat["summary"] == original["summary"] and repeat["trials"] == original["trials"],
                "uninterrupted trial sequence or ledger differs from resumed run")
        baseline, mechanism = (rows[*KNOWN, mode] for mode in MODES)
        require(zero["summary"]["comparison_steps"] == 0 and compare(baseline, zero)["different_proposals"] == 0
                and zero["summary"]["winner_trial"] == baseline["summary"]["winner_trial"],
                "zero pair budget changed the known tie or spent production work")
        require(mechanism["trials"][2]["event"]["winner_after"] == 2 and baseline["trials"][2]["event"]["winner_after"] == 0
                and mechanism["trials"][3]["parent"] == 2, "known order-13 mechanism failed to alter next mutation parent")
        final["mechanism_comparison"] = compare(baseline, mechanism)
        final["valid_campaign"] = final["source_stable"]
    except Exception as exc:
        final.update(valid_campaign=False, error={"type": type(exc).__name__, "reason": str(exc)[:4096]})
    emit(final)
    return 0 if final["valid_campaign"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
