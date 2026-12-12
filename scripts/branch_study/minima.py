"""Seek independently verified integer minima for every archived packing success."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from time import process_time_ns

from qeclang.decoding import BranchDecoder
from qeclang.decoding.minimum_prices import propose_minimum_correction
from qeclang.decoding.redundant.certificate import check_redundant_minimum
from qeclang.decoding.redundant.producer import propose_redundant_minimum
from . import protocol
from .coverage import _admit, _campaign, _rows, _solve
from .replay import _COUNTERS, _encode


PAIR_BUDGETS = (32, 128, 1024)
STAGES = ("direct_integer", "direct_numeric", *(f"pair_{cap}" for cap in PAIR_BUDGETS))


def _backend():
    try:
        import numpy
        import scipy.optimize
    except ImportError:
        return {"available": False, "reason": "SciPy or NumPy unavailable"}
    return {"available": callable(scipy.optimize.linprog), "scipy": scipy.__version__, "numpy": numpy.__version__}


def _stages():
    return {s: Counter(calls=0, inconclusive=0, certified=0, proposal_cpu_ns=0, checker_cpu_ns=0,
                       price_bytes=0, proof_bytes=0, retained_rows=0, peak_retained_rows=0) for s in STAGES}


def _prove(checks, syndrome, correction, stages):
    args = checks, syndrome, correction
    for name, cap in zip(STAGES, (0, None, *PAIR_BUDGETS), strict=True):
        counts = stages[name]
        counts["calls"] += 1
        start = process_time_ns()
        if cap is None:
            result = propose_minimum_correction(*args)
        elif cap == 0:
            result = propose_minimum_correction(*args, max_entries=0)
        else:
            result = propose_redundant_minimum(*args, pair_rows=cap)
        counts["proposal_cpu_ns"] += process_time_ns()-start
        if result is None:
            counts["inconclusive"] += 1
            continue
        wire = _encode(result)
        record = json.loads(wire)
        start = process_time_ns()
        valid = check_redundant_minimum(checks, syndrome, record)
        counts["checker_cpu_ns"] += process_time_ns()-start
        inner = record.get("proof", record)
        if valid is not True or inner["correction"] != hex(correction):
            raise ValueError("proposal did not certify the submitted packing correction")
        retained = len(record.get("combinations", ()))
        if retained > (cap or 0):
            raise ValueError("too many retained pair rows")
        counts["certified"] += 1
        counts["proof_bytes"] += len(wire)-1
        counts["price_bytes"] += len(_encode(inner["prices"]))-1
        counts["retained_rows"] += retained
        counts["peak_retained_rows"] = max(counts["peak_retained_rows"], retained)
        return name, record
    return "unresolved", None


def _packing(row, sector, decoder, counts):
    trial = row["trial"]
    observation = row["sectors"][sector]
    baseline = observation["baseline"]
    if baseline not in ("converged", "osd0") or type(observation["iterations"]) is not int:
        raise ValueError("invalid recorded baseline status")
    counts[baseline] += 1
    counts["iterations"] += observation["iterations"]
    original = trial["source"]
    current = int(original["validated_correction"][sector], 16)
    syndrome = int(original["syndrome"]["sz" if sector == "x" else "sx"], 16)
    search, chosen = None, current
    if baseline == "osd0":
        answer, chosen = _solve(decoder, syndrome, current, counts)
        search = dict(status=answer.status, nodes=answer.nodes, weight=answer.weight,
                      error=hex(answer.error) if answer.success else None)
    expected = dict(baseline=baseline, iterations=observation["iterations"], replaced=current != chosen, search=search)
    if (_encode(expected) != _encode(observation)
            or trial["target"]["validated_correction"][sector] != hex(chosen)):
        raise ValueError("packing result differs from the archived trial")
    if search is not None and answer.success:
        return syndrome, answer.error, current.bit_count()
    return None


def _evaluate(code, data, record, trials):
    decoders = {sector: BranchDecoder(checks, bound="packing", **protocol.OPTIONS)
                for sector, checks in (("x", code.hz), ("z", code.hx))}
    counts = {sector: dict.fromkeys((*_COUNTERS, "ties", "cpu_ns"), 0) for sector in decoders}
    stages, successes = _stages(), Counter()
    examples, unresolved_examples, digest = {}, [], sha256()
    for row in _rows(data, trials):
        for sector, decoder in decoders.items():
            candidate = _packing(row, sector, decoder, counts[sector])
            if candidate is None:
                continue
            syndrome, correction, old_weight = candidate
            stage, proof = _prove(decoder.checks, syndrome, correction, stages)
            successes[stage] += 1
            index = row["trial"]["trial_index"]
            digest.update(_encode([index, sector, stage, proof]))
            category = "first_unresolved" if proof is None else "first_extended" if "proof" in proof else None
            if category and (category not in examples or proof is None and len(unresolved_examples) < 8):
                example = dict(trial_index=index, sector=sector, syndrome=hex(syndrome),
                               correction=hex(correction), weight=correction.bit_count(),
                               osd_weight=old_weight, stage=stage, receipt=proof)
                examples.setdefault(category, example)
                if proof is None:
                    unresolved_examples.append(example)
    for sector, totals in counts.items():
        if _encode({k: totals[k] for k in _COUNTERS}) != _encode(record["sectors"][sector]):
            raise ValueError("replayed packing counters disagree with archived totals")
    found = sum(part["found"] for part in counts.values())
    if found != sum(successes.values()):
        raise ArithmeticError("lost a solved packing occurrence")
    return dict(found=found, certified=found-successes["unresolved"], unresolved=successes["unresolved"],
                first_success={k: successes[k] for k in STAGES}, packing=counts, stages=stages,
                examples=examples, unresolved_examples=unresolved_examples, proof_stream_sha256=digest.hexdigest())


def analyze(campaign, directory, *, smoke=False):
    mode, trials, jobs, setups, records, digest = _campaign(campaign, smoke)
    backend, results = _backend(), []
    for (case, seed), p in jobs.items():
        code, record = setups[case][0], records[case, seed]
        data = _admit(Path(directory)/f"{case}-{seed}.jsonl", code, record, p, seed, trials, smoke)
        results.append(dict(case=case, p=p, seed=seed, trials=trials, sha256=record["sha256"],
                            **_evaluate(code, data, record, trials)))
    return dict(schema="qeclang.branch_minima_study.v1", status="checked", campaign_sha256=digest,
                source_mode=mode, bp_osd_replayed=smoke, fresh_samples=False, scope="exploratory_archived_trials",
                unit="each_solved_packing_sector_including_ties", deduplicated=False,
                pair_selection_pilot={"case": "target", "p": .07, "first_solved_sectors": 100},
                pair_budgets=PAIR_BUDGETS, backend=backend, conditions=results,
                unresolved_meaning="no_certificate_obtained_including_solver_refusals",
                **protocol.provenance())


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("campaign", type=Path)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--smoke", action="store_true", help="use archived eight-trial conditions and replay BP")
    args = parser.parse_args(argv)
    try:
        report = analyze(args.campaign, args.directory, smoke=args.smoke)
    except (OSError, TypeError, ValueError, KeyError, ArithmeticError, RecursionError) as error:
        print(json.dumps({"status": "refused", "reason": str(error)[:512]}))
        return 2
    print(json.dumps(report, sort_keys=True, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
