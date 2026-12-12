"""Compare two 126-qubit codes under identical IID Pauli errors and perfect syndromes."""
import argparse
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter_ns

from order63_decoding.transcript import BP_OPTIONS, MAX_ROW_BYTES, MeasuredBP, Transcript, inspect_file
from order63_decoding.transcript import SCHEMA as SHOT_SCHEMA
from qeclang.analysis.certificate_io import presentation_fingerprint
from qeclang.codes import SparseCSSCode
from qeclang.constructions.records import fingerprint, load, to_dict
from qeclang.decoding.matched import MatchedDecodingLimits, simulate_matched_css_memory
from qeclang.provenance import runtime_provenance
from qeclang.workflow.lift_relations import check_lift


SCHEMA = "qeclang.order63_decoding_campaign.v1"
ROOT = Path(__file__).resolve().parents[1]
SOURCE = "examples/constructions/generalized_bicycle_a2.json"
TARGET = "examples/constructions/cyclic_126_30_10.json"
PROBABILITIES = (0.01, 0.03, 0.05, 0.07)
PRIMARY_SEEDS = (2097593, 2097599, 2097611, 2097623)
SMOKE_SEEDS = (909001, 909007, 909017, 909023)
IDENTITY_SEEDS = (2097641, 2097659)
SMOKE_IDENTITY_SEEDS = (909031, 909037)
CONFIDENCE = 0.9875
LIMITS = MatchedDecodingLimits(max_qubits=126, max_checks=63, max_edges=630,
                              max_frame_bits=3*126**2, max_validation_work=4536,
                              max_osd_bits=63*127, max_trials=2000, max_iterations=30, max_site_draws=126*2000)


def presentation(path, expected_k):
    lift = load(ROOT/path)
    code = lift.lower(max_sites=126, max_bits=5*63**2, max_blocks=4)
    check_lift(lift, code)
    sparse = SparseCSSCode.from_packed(code, max_validation_work=LIMITS.max_validation_work)
    if (code.n, code.k, code.hx.nnz, code.hz.nnz) != (126, expected_k, 630, 630):
        raise ValueError("unexpected physical dimensions or check incidence")
    return code, {"manifest": to_dict(lift), "construction": fingerprint(lift), "file": path,
                  "presentation": presentation_fingerprint(code), "locality": asdict(sparse.locality),
                  "n": code.n, "k": code.k, "rank_x": code.hx.rank(), "rank_z": code.hz.rank()}


def _validate(row):
    trials, result = row["trials"], row["result"]
    cells = result["outcomes"]
    if result["statistics"]["confidence"] != CONFIDENCE or result["physical_error_probability"] != row["p"]:
        raise ValueError("experiment probability or confidence differs from the protocol")
    if row["case"] == "comparison" and (result["source_k"], result["target_k"]) != (28, 30):
        raise ValueError("unexpected ordered logical dimensions")
    if sum(sum(counts.values()) for counts in cells.values()) != trials or row["transcript"]["rows"] != trials:
        raise ValueError("incomplete outcome counts or transcript")
    for costs in row["cost"].values():
        if costs["calls"] != trials or any(sum(counts.values()) != trials for counts in costs["status"].values()):
            raise ValueError("incomplete sector terminations")
        if any(counts["fallback_limit"] for counts in costs["status"].values()):
            raise ValueError("full OSD0 payload unexpectedly refused")
    if row["case"].startswith("identity"):
        if (result["source"] != result["target"] or
                any(count for a, counts in cells.items() for b, count in counts.items() if a != b)):
            raise ValueError("identity control contains discordant outcomes")
        if any(row["cost"]["source"][k] != row["cost"]["target"][k] for k in ("status", "iterations")):
            raise ValueError("identity control decoders terminated differently")


def observe(directory, case, source, target, p, seed, trials):
    path = directory / f"{case}-{seed}.jsonl"
    row = {"kind": "condition", "case": case, "p": p, "seed": seed, "trials": trials, "status": "error",
           "cost": {}, "result": None, "transcript": {"file": path.name}, "audit": None}
    start = perf_counter_ns()
    try:
        decoders = {"source": MeasuredBP(source, p), "target": MeasuredBP(target, p)}
        row["cost"] = {arm: decoder.cost for arm, decoder in decoders.items()}
        with path.open("xb") as stream:
            log = Transcript(stream, decoders)
            try:
                row["result"] = simulate_matched_css_memory(
                    source, target, p, trials=trials, seed=seed, iterations=BP_OPTIONS["max_iterations"],
                    confidence=CONFIDENCE, limits=LIMITS, source_decoder=decoders["source"],
                    target_decoder=decoders["target"], observe=log)
            finally:
                row["transcript"].update(rows=log.count, bytes=stream.tell(), sha256=log.digest.hexdigest())
        row["simulation_ns"] = perf_counter_ns()-start
        _validate(row)
        begin = perf_counter_ns()
        row["audit"] = inspect_file(path, source, target, row, LIMITS)
        row["audit_ns"] = perf_counter_ns()-begin
        row["status"] = "complete"
    except Exception as error:
        row["error"] = {"type": type(error).__name__, "reason": str(error)[:4096]}
    row["elapsed_ns"] = perf_counter_ns()-start
    return row


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True, help="fresh directory for per-condition transcripts")
    parser.add_argument("--smoke", action="store_true", help="eight trials per condition with separate seeds")
    args = parser.parse_args(argv)
    try:
        args.output_dir.mkdir(parents=True, exist_ok=False)
    except FileExistsError:
        parser.error("--output-dir must be a fresh directory")
    seeds = SMOKE_SEEDS if args.smoke else PRIMARY_SEEDS
    controls = SMOKE_IDENTITY_SEEDS if args.smoke else IDENTITY_SEEDS
    trials, identity_trials = (8, 8) if args.smoke else (2000, 64)
    files = ("scripts/benchmark_order63_decoding.py", "scripts/order63_decoding/transcript.py", SOURCE, TARGET)

    def hashes():
        return {name: sha256((ROOT/name).read_bytes()).hexdigest() for name in files}

    runtime, inputs = runtime_provenance(), hashes()
    header = {"schema": SCHEMA, "mode": "smoke" if args.smoke else "primary", "runtime": runtime,
              "input_sha256": inputs}

    def emit(row):
        print(json.dumps({**header, **row}, sort_keys=True, allow_nan=False), flush=True)

    source, left = presentation(SOURCE, 28)
    target, right = presentation(TARGET, 30)
    emit({"kind": "protocol", "source": left, "target": right, "limits": asdict(LIMITS),
          "probabilities": PROBABILITIES, "seeds": seeds, "trials_per_probability": trials,
          "bp_options": BP_OPTIONS, "identity_seeds": controls, "identity_probability": 0.05,
          "identity_trials": identity_trials, "confidence": CONFIDENCE, "transcript_schema": SHOT_SCHEMA,
          "max_row_bytes": MAX_ROW_BYTES, "effect_family": "four_target_minus_source_block_failure_probabilities",
          "bonferroni_confidence_floor": 0.95})
    cases = [("identity_source", source, source, 0.05, controls[0], identity_trials),
             ("identity_target", target, target, 0.05, controls[1], identity_trials)]
    cases.extend(("comparison", source, target, p, seed, trials) for p, seed in zip(PROBABILITIES, seeds, strict=True))
    failed, effects = [], []
    for case in cases:
        row = observe(args.output_dir, *case)
        emit(row)
        if row["status"] != "complete":
            failed.append({"case": row["case"], "p": row["p"], "seed": row["seed"]})
        elif row["case"] == "comparison":
            stats = row["result"]["statistics"]
            effects.append({"p": row["p"], "difference": stats["difference_target_minus_source"],
                            "interval": stats["difference_interval"]})
    stable = runtime == runtime_provenance() and inputs == hashes()
    valid = stable and not failed and len(effects) == len(PROBABILITIES)
    emit({"kind": "summary", "source_stable": stable, "valid_campaign": valid, "failed_conditions": failed,
          "effects_target_minus_source": effects})
    return 0 if valid else 2


if __name__ == "__main__":
    raise SystemExit(main())
