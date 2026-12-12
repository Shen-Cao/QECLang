"""Recompute paired effects and diagnose the fixed order-63 decoder transcripts."""
import argparse
import json
from pathlib import Path

import benchmark_order63_decoding as study
from order63_decoding.diagnostics import Diagnostics
from qeclang.decoding.paired_stats import paired_failure_statistics


def _canonical(value):
    return json.dumps(value, sort_keys=True, allow_nan=False)


def _read(path):
    rows = []
    with path.open("rb") as stream:
        for _ in range(8):
            raw = stream.readline(131_073)
            if not raw or len(raw) > 131_072:
                raise ValueError("missing or oversized campaign row")
            row = json.loads(raw)
            if type(row) is not dict or (_canonical(row) + "\n").encode("ascii") != raw:
                raise ValueError("expected the canonical benchmark JSONL")
            if row["schema"] != study.SCHEMA:
                raise ValueError("unexpected campaign schema")
            rows.append(row)
        if stream.read(1):
            raise ValueError("trailing campaign records")
    return rows


def _statistics(audit):
    cells, arms = audit["outcomes"], audit["arm_outcomes"]
    both_ok = cells["success"]["success"]
    target_only = arms["source"]["success"] - both_ok
    source_only = arms["target"]["success"] - both_ok
    both_fail = audit["trials"] - both_ok - target_only - source_only
    return paired_failure_statistics(both_ok, target_only, source_only, both_fail,
                                     confidence=study.CONFIDENCE)


def inspect(path, directory, *, smoke=False, replay_all=False):
    """Inspect recorded trials and inference. Timings and host provenance are descriptive."""
    mode = "smoke" if smoke else "primary"
    seeds = study.SMOKE_SEEDS if smoke else study.PRIMARY_SEEDS
    controls = study.SMOKE_IDENTITY_SEEDS if smoke else study.IDENTITY_SEEDS
    trials, identities = (8, 8) if smoke else (2000, 64)
    protocol, *rows, summary = _read(path)
    a, left = study.presentation(study.SOURCE, 28)
    b, right = study.presentation(study.TARGET, 30)
    expected = {"kind": "protocol", "mode": mode, "source": left, "target": right,
                "probabilities": study.PROBABILITIES, "seeds": seeds, "bp_options": study.BP_OPTIONS,
                "confidence": study.CONFIDENCE, "trials_per_probability": trials, "identity_seeds": controls,
                "identity_trials": identities, "identity_probability": .05}
    if any(_canonical(protocol[k]) != _canonical(v) for k, v in expected.items()):
        raise ValueError("unexpected study design")
    cases = [("identity_source", a, a, .05, controls[0], identities),
             ("identity_target", b, b, .05, controls[1], identities)]
    cases.extend(("comparison", a, b, p, seed, trials)
                 for p, seed in zip(study.PROBABILITIES, seeds, strict=True))
    records, effects = [], []
    for row, (case, source, target, p, seed, count) in zip(rows, cases, strict=True):
        filename = f"{case}-{seed}.jsonl"
        if (row["kind"] != "condition" or row["status"] != "complete" or row["mode"] != mode
                or (row["case"], row["p"], row["seed"], row["trials"]) != (case, p, seed, count)
                or row["transcript"]["file"] != filename):
            raise ValueError("unexpected or incomplete condition")
        analysis = Diagnostics(source, target, p, replay_all) if case == "comparison" else None
        audit = study.inspect_file(directory/filename, source, target, row, study.LIMITS, observe=analysis)
        statistics = _statistics(audit)
        if (_canonical(audit) != _canonical(row["audit"])
                or _canonical(statistics) != _canonical(row["result"]["statistics"])):
            raise ValueError("stored audit or statistics differ from direct inspection")
        if analysis is not None:
            effects.append({"p": p, "difference": statistics["difference_target_minus_source"],
                            "interval": statistics["difference_interval"]})
            records.append({"p": p, "seed": seed, "stream_sha256": audit["stream_sha256"],
                            "statistics": statistics, "diagnostics": analysis.finish()})
    if (summary["kind"] != "summary" or summary["mode"] != mode or summary["valid_campaign"] is not True
            or summary["failed_conditions"] != [] or summary["source_stable"] is not True
            or _canonical(summary["effects_target_minus_source"]) != _canonical(effects)):
        raise ValueError("campaign summary disagrees with the measured trials")
    return {"schema": "qeclang.order63_decoding_diagnostics.v1", "mode": mode, "status": "checked",
            "redecoded_comparisons": "all" if replay_all else "lightest_observed_failures",
            "identity_trials_checked": 2*identities, "comparisons": records}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("campaign", type=Path, help="benchmark JSONL")
    parser.add_argument("directory", type=Path, help="associated transcript directory")
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--replay-all", action="store_true", help="re-decode every comparison trial")
    args = parser.parse_args(argv)
    try:
        result = inspect(args.campaign, args.directory, smoke=args.smoke, replay_all=args.replay_all)
    except (OSError, ArithmeticError, TypeError, ValueError, KeyError, RecursionError) as exc:
        print(_canonical({"status": "refused", "reason": str(exc)[:512]}))
        return 2
    print(_canonical(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
