"""Compare targeted threshold refinement against fresh paired assessments on fixed M11 trials."""
import argparse
from contextlib import nullcontext
from dataclasses import asdict, replace
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns

import benchmark_checked_study as cohort
import checked_study_oracle as oracle
from qeclang.constructions.records import from_dict
from qeclang.experiments.assessment import AssessmentLimits, assess_css
from qeclang.experiments.checked_score import inspect_representative
from qeclang.experiments.checked_study import read_checked_trial, run_checked_study
from qeclang.experiments.decision_inspection import inspect_contender_decision
from qeclang.experiments.refinement_decision import ContenderLimits, compare_study_contenders
from qeclang.provenance import runtime_provenance

SCHEMA = "qeclang.threshold_refinement_campaign.v1"
BUDGETS = (0, 100, 250_000)
ARMS = ("incumbent", "challenger")
CONDITIONS = tuple((order, identity) for order in (11, 13) for identity in ("description", "affine"))
ASSESSMENT = AssessmentLimits(max_axis=26, exclusion_through=4, exclusion_method="syndrome_classes",
                              max_exclusion_steps=BUDGETS[-1])


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def bounds(interval):
    return [interval["lower_bound"], interval["upper_bound"]]


def decision(intervals):
    left, right = (intervals[arm] for arm in ARMS)
    if right[0] > left[1]:
        return "challenger_better"
    if left[0] > right[1]:
        return "incumbent_better"
    return "equal" if left[0] == left[1] == right[0] == right[1] else "unresolved"


def database_hashes(path):
    sums = {}
    for suffix in ("", "-wal", "-journal"):
        file = Path(str(path) + suffix)
        if file.is_file():
            with file.open("rb") as stream:
                digest = sha256()
                total = 0
                for chunk in iter(lambda: stream.read(1 << 16), b""):
                    total += len(chunk)
                    require(total <= 32_000_000, "campaign database exceeds its 32 MB hashing cap")
                    digest.update(chunk)
                sums[suffix or "main"] = digest.hexdigest()
    return sums


def fresh_assessment(path, allowance):
    """Collect independent fresh scores with the same depth and historical witness inputs."""
    final, records = {}, {}
    remaining = allowance
    for arm, trial in (("challenger", 2), ("incumbent", 0)):
        start = perf_counter_ns()
        stored = read_checked_trial(path, trial, max_bytes=cohort.READ_BYTES)
        spec, score = from_dict(stored["representative"]), stored["score"]
        review = inspect_representative(spec, score, limits=ASSESSMENT)
        require(review["reader_status"] == "checked" and review["status"] == "scored",
                "fresh-assessment control requires a checked historical score")
        witnesses = [n["params"]["certificate"] for n in score["program"]["nodes"] if n["op"] == "css.import_witness"]
        supplied = {w["claim"]["sector"]: w for w in witnesses}
        require(len(witnesses) == 2 and set(supplied) == {"x", "z"}, "expected a witness for each sector")
        code = spec.lower(max_sites=26, max_bits=50_000, max_blocks=4)
        setup_ns = perf_counter_ns() - start
        start = perf_counter_ns()
        result = assess_css(code, limits=replace(ASSESSMENT, max_exclusion_steps=remaining), upper_witnesses=supplied)
        elapsed = perf_counter_ns() - start
        require(result["source"] == score["source"] and result["pauli"] is not None
                and result["inspection"]["status"] == "checked", "fresh assessment did not return an inspected interval")
        old, new = bounds(review["pauli"]), bounds(result["pauli"])
        joint = [max(old[0], new[0]), min(old[1], new[1])]
        require(joint[0] <= joint[1], "fresh and historical checked claims contradict each other")
        work = result["work"]
        require(0 <= work["exclusion_steps"] <= remaining and work["basis_proxy_bits"] == 0,
                "fresh control exceeded its producer allowance or prepared a new logical basis")
        records[arm] = {"trial": trial, "representative": score["representative"], "historical": old,
                        "fresh": new, "joint": joint, "producer_allowance": remaining, "work": work,
                        "setup_ns": setup_ns, "assessment_ns": elapsed, "historical_reader": review["reader_usage"],
                        "program": result["program"], "run": result["run"],
                        "selected_bytes": stored["selected_bytes"],
                        "upper_witness_weights": {s: w["claim"]["distance_upper_bound"] for s, w in supplied.items()}}
        final[arm] = joint
        remaining -= work["exclusion_steps"]
    return {"arms": records, "producer_steps": allowance - remaining, "decision": decision(final),
            "fresh_only_decision": decision({arm: r["fresh"] for arm, r in records.items()})}


def physical_oracle(path, trials, config):
    observed = {}
    for arm, trial in zip(ARMS, trials):
        stored = read_checked_trial(path, trial, max_bytes=cohort.READ_BYTES)
        require(stored["config"] == asdict(config), "database differs from the fixed M11 configuration")
        if stored["score"] is None or stored["score"]["status"] != "scored":
            observed[arm] = None
            continue
        reference = oracle.finite_distance(stored["representative"], through=5)
        require(oracle.check_score(stored["score"], reference) == "exact_oracle",
                "five-layer external oracle did not settle the historical representative distance")
        observed[arm] = {"distance": reference["pauli"]["lower"], "representative": stored["representative_fingerprint"],
                         "sectors": reference["sectors"]}
    return observed


def verify(row):
    report, review = row["targeted"], row["standalone"]
    observed = row["oracle"]
    if row["case"] == "ineligible":
        require(report["status"] == "ineligible" and review["reader_status"] == "no_finite_comparison",
                "historically unscored proposal yielded a finite decision")
        require(report["usage"]["exclusion_steps"] == 0, "ineligible pair consumed threshold-production steps")
        return
    require(report["status"] == "checked" and review["reader_status"] == "checked"
            and review["decision"] == report["decision"], "portable decision could not be independently checked")
    intervals = {}
    for arm in ARMS:
        subject = report["subjects"][arm]
        baseline, final = bounds(subject["baseline"]), bounds(subject["final"])
        d = observed[arm]["distance"]
        require(subject["representative_fingerprint"] == observed[arm]["representative"],
                "finite oracle and comparison concern different representative manifests")
        require(baseline[0] <= final[0] <= d <= final[1] <= baseline[1],
                "targeted comparison lost a checked endpoint or excluded the independent distance")
        intervals[arm] = final
        if "fresh" in row:
            f = row["fresh"]["arms"][arm]
            require(f["representative"] == observed[arm]["representative"] and f["historical"] == baseline
                    and f["fresh"][0] <= d <= f["fresh"][1], "fresh assessment disagrees with independent oracle")
    expected = decision(intervals)
    if row["case"] == "same_representative":
        require(report["decision"] == "same_representative" and report["usage"]["calls"] == 0,
                "repeat representative used new science or yielded a different decision")
    else:
        require(report["decision"] == expected, "comparison decision differs from the two checked intervals")
    if row["case"] == "one_call":
        prior = report["subjects"]["challenger"]["baseline"]["lower_bound"]
        require(report["usage"]["calls"] == 1 and expected == "unresolved"
                and intervals["challenger"][0] > prior,
                "single-call control failed to strengthen the challenger while preserving interval overlap")
    require(report["usage"]["exclusion_steps"] <= row["budget"] and report["usage"]["calls"] <= row["max_calls"],
            "comparison exceeded its shared work cap")


def observe(name, path, config, trials, budget, max_calls):
    row = {"kind": "condition", "case": name, "order": config.lift, "identity": config.identity,
           "trials": list(trials), "budget": budget, "max_calls": max_calls, "status": "error"}
    try:
        limits = ContenderLimits(max_calls=max_calls, max_exclusion_steps=budget, assessment=ASSESSMENT)
        start = perf_counter_ns()
        row["targeted"] = compare_study_contenders(path, *trials, limits=limits)
        row["targeted_ns"] = perf_counter_ns() - start
        start = perf_counter_ns()
        row["standalone"] = inspect_contender_decision(row["targeted"], limits=limits)
        row["standalone_ns"] = perf_counter_ns() - start
        if name == "ordinary":
            row["fresh"] = fresh_assessment(path, budget)
        row["oracle"] = physical_oracle(path, trials, config)
        verify(row)
        row["status"] = "checked"
    except Exception as exc:
        row["error"] = {"type": type(exc).__name__, "reason": str(exc)[:4096]}
    return row


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study-dir", type=Path,
                        help="read existing M11 campaign databases; default regenerates four in a temporary directory")
    args = parser.parse_args(argv)
    runtime = runtime_provenance()
    paths = (Path(__file__), Path(oracle.__file__), Path(cohort.__file__))

    def hashes():
        return {p.name: sha256(p.read_bytes()).hexdigest() for p in paths}

    scripts = hashes()

    def emit(row):
        print(json.dumps({"schema": SCHEMA, "runtime": runtime, "scripts": scripts, **row},
                         allow_nan=False, sort_keys=True), flush=True)

    failed, costs = [], {}
    with TemporaryDirectory() if args.study_dir is None else nullcontext(args.study_dir) as directory:
        emit({"kind": "protocol", "conditions": CONDITIONS, "budgets": BUDGETS,
              "assessment": asdict(ASSESSMENT), "database_mode": "regenerate" if args.study_dir is None else "existing"})
        for order, identity in CONDITIONS:
            config = cohort.policy(order, "mutate", identity)
            path = Path(directory) / f"l{order}_mutate_{identity}.sqlite"
            if args.study_dir is None:
                run_checked_study(path, config, target_trials=config.max_trials)
            before = database_hashes(path)
            jobs = [("ordinary", (0, 2), budget, 2) for budget in BUDGETS]
            if (order, identity) == (13, "affine"):
                jobs += [("one_call", (0, 2), BUDGETS[-1], 1), ("same_representative", (0, 9), BUDGETS[-1], 2)]
            if (order, identity) == (13, "description"):
                jobs.append(("ineligible", (0, 6), BUDGETS[-1], 2))
            for name, trials, budget, calls in jobs:
                row = observe(name, path, config, trials, budget, calls)
                emit(row)
                if row["status"] != "checked":
                    failed.append([order, identity, name, budget])
                elif name == "ordinary":
                    totals = costs.setdefault(budget, {mode: {"pairs": 0, "conclusive": 0, "strict": 0, "steps": 0}
                                                       for mode in ("targeted", "fresh")})
                    for mode in totals:
                        result = row[mode]
                        totals[mode]["pairs"] += 1
                        totals[mode]["conclusive"] += result["decision"] != "unresolved"
                        totals[mode]["strict"] += result["decision"] in ("challenger_better", "incumbent_better")
                        totals[mode]["steps"] += (result["usage"]["exclusion_steps"] if mode == "targeted"
                                                  else result["producer_steps"])
            unchanged = bool(before) and before == database_hashes(path)
            emit({"kind": "input_check", "order": order, "identity": identity,
                  "database_hashes_before": before, "unchanged": unchanged})
            if not unchanged:
                failed.append([order, identity, "database_changed_or_missing"])
    stable = runtime == runtime_provenance() and scripts == hashes()
    emit({"kind": "summary", "ordinary": costs, "failed_conditions": failed,
          "source_stable": stable, "valid_campaign": stable and not failed})
    return 0 if stable and not failed else 2


if __name__ == "__main__":
    raise SystemExit(main())
