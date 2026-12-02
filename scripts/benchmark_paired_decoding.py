"""Paired BB72 memory experiment with equivalent check generators and perfect syndromes."""
import argparse
from collections import Counter
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter_ns

from qeclang.algebra import BinaryMatrix
from qeclang.analysis.certificate_io import presentation_fingerprint
from qeclang.analysis.logicals import css_logicals
from qeclang.archive.permutation_relation import METRIC_SCHEMA
from qeclang.catalog.published_bb import bb_case, build_published_bb
from qeclang.codes import CSSCode, SparseCSSCode
from qeclang.decoding import CSSBPDecoder, CSSDecodeResult, DecodeResult
from qeclang.decoding.paired import simulate_paired_css_memory
from qeclang.provenance import runtime_provenance

SCHEMA = "qeclang.bb72_paired_campaign.v1"
PROBABILITIES = (0.01, 0.03, 0.05)
PRIMARY_SEEDS = (104729, 130363, 155921)
SMOKE_SEEDS = (200003, 200009, 200017)
FULL_OSD_BITS = 36 * (72 + 1)
BP_OPTIONS = {"max_iterations": 30, "min_sum_scale": 0.8, "damping": 0.0,
              "llr_clip": 50.0, "fallback": "osd0",
              "max_variables": 72, "max_checks": 36, "max_edges": 512}


def presentation_pair(source, *, mix):
    """Each pairwise row addition is its own inverse in GF(2)."""
    matrices, maps = [], {}
    for sector, checks in (("x", source.hx), ("z", source.hz)):
        rows = list(checks.rows)
        supports = [[i] for i in range(checks.nrows)]
        if mix:
            for i in range(0, checks.nrows - 1, 2):
                rows[i] ^= rows[i + 1]
                supports[i].append(i + 1)
        matrices.append(BinaryMatrix(tuple(rows), checks.ncols))
        maps[f"{sector}_forward"] = supports
        maps[f"{sector}_reverse"] = [row.copy() for row in supports]
    target = CSSCode(*matrices)
    return target, {"schema": METRIC_SCHEMA, "source": presentation_fingerprint(source),
                    "target": presentation_fingerprint(target),
                    "permutation": list(range(source.n)), "maps": maps}


class MeasuredBP(CSSBPDecoder):
    def __init__(self, code, probability, osd_bits):
        start = perf_counter_ns()
        super().__init__(code, 2 * probability / 3, 2 * probability / 3,
                         max_osd_bits=osd_bits, **BP_OPTIONS)
        self.cost = {"construction_ns": perf_counter_ns() - start, "decode_ns": 0, "calls": 0,
                     "iterations": {"x": 0, "z": 0}, "status": {"x": Counter(), "z": Counter()}}

    def decode(self, sx, sz):
        start = perf_counter_ns()
        self.cost["calls"] += 1
        try:
            result = super().decode(sx, sz)
        finally:
            self.cost["decode_ns"] += perf_counter_ns() - start
        for name, part in (("x", result.x), ("z", result.z)):
            self.cost["iterations"][name] += part.iterations
            self.cost["status"][name][part.status] += 1
        return result


class FixedCorrection:
    """Zero-noise control decoder that returns a specified target X word."""
    name = "fixed_control_correction"

    def __init__(self, code, word):
        self.code = code
        self.configuration = {"x": word, "z": 0}
        self.correction = CSSDecodeResult(DecodeResult(word, word.bit_count(), 0, "found"),
                                          DecodeResult(0, 0, 0, "found"))

    def decode(self, sx, sz):
        if sx or sz:
            raise ValueError("fixed-correction control requires the all-I shot")
        return self.correction


def observe(case, source, target, relation, p, seed, trials, *, osd_bits=FULL_OSD_BITS,
            fixed_word=None, expected=None):
    row = {"kind": "condition", "case": case, "p": p, "seed": seed, "trials": trials,
           "source": relation["source"], "target": relation["target"],
           "status": "error", "result": None, "cost": {}}
    start = perf_counter_ns()
    try:
        left = MeasuredBP(source, p, osd_bits)
        row["cost"]["source"] = left.cost
        if fixed_word is None:
            right = MeasuredBP(target, p, osd_bits)
            row["cost"]["target"] = right.cost
        else:
            right = FixedCorrection(target, fixed_word)
        result = simulate_paired_css_memory(source, target, relation, p, trials=trials, seed=seed,
                                           iterations=30, confidence=.95,
                                           source_decoder=left, target_decoder=right)
        row["result"] = result
        cells = result["outcomes"]
        if (sum(sum(counts.values()) for counts in cells.values()) != trials
                or any(arm["calls"] != trials for arm in row["cost"].values())):
            raise ValueError("incomplete paired counts or decoder calls")
        if osd_bits == FULL_OSD_BITS and any(counts["fallback_limit"] for arm in row["cost"].values()
                                             for counts in arm["status"].values()):
            raise ValueError("full augmented-matrix budget unexpectedly refused OSD0")
        if case == "identity":
            if any(count for a, counts in cells.items() for b, count in counts.items() if a != b):
                raise ValueError("identity control contains discordant outcomes")
        if expected is not None and cells["success"][expected] != trials:
            raise ValueError(f"all-I control expected source success and target {expected}")
        row["status"] = "complete"
    except Exception as error:
        row["error"] = {"type": type(error).__name__, "reason": str(error)[:4096]}
    row["elapsed_ns"] = perf_counter_ns() - start
    return row


def controls(source):
    logical = css_logicals(source)
    logical_x, dual_z = logical.x[0], logical.z[0]
    stabilizer = source.hx.rows[0]
    if (not stabilizer or source.hz.matvec(stabilizer) or not source.hx.contains(stabilizer)
            or source.hz.matvec(logical_x) or source.hx.matvec(dual_z)
            or (logical_x & dual_z).bit_count() % 2 != 1 or not source.hz.matvec(1)):
        raise ValueError("BB72 control words failed exact algebraic checks")
    return {"zero": {"word": 0, "expected": "success"},
            "stabilizer": {"word": stabilizer, "expected": "success"},
            "logical": {"word": logical_x, "dual_z": dual_z, "expected": "logical_failure"},
            "wrong_syndrome": {"word": 1, "expected": "decoder_failure"}}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke", action="store_true", help="use eight pairs per comparison and separate seeds")
    parser.add_argument("--osd-bits", type=int, choices=(2592, FULL_OSD_BITS), default=FULL_OSD_BITS,
                        help="2628 admits the augmented solve; 2592 replays the budget control")
    args = parser.parse_args(argv)
    mode = "smoke" if args.smoke else "primary"
    seeds = SMOKE_SEEDS if args.smoke else PRIMARY_SEEDS
    trials = 8 if args.smoke else 1000
    runtime = runtime_provenance()
    script_sha256 = sha256(Path(__file__).read_bytes()).hexdigest()
    header = {"schema": SCHEMA, "mode": mode, "osd_bits": args.osd_bits,
              "runtime": runtime, "script_sha256": script_sha256}

    def emit(row):
        print(json.dumps({**header, **row}, allow_nan=False, sort_keys=True), flush=True)

    source = build_published_bb("bb_72").lower(max_sites=72, max_bits=65536, max_blocks=4)
    target, relation = presentation_pair(source, mix=True)
    baseline, identity = presentation_pair(source, mix=False)
    fixtures = controls(source)
    identity_trials = 8 if args.smoke else 64
    emit({"kind": "protocol", "recipe": bb_case("bb_72").to_dict(),
          "probabilities": PROBABILITIES, "seeds": seeds, "trials_per_probability": trials,
          "confidence": .95, "bp_options": {**BP_OPTIONS, "max_osd_bits": args.osd_bits}, "identity_seed": 196613,
          "identity_trials": identity_trials, "identity_probability": .05,
          "all_i_controls": fixtures, "all_i_seed": 0, "all_i_trials_per_control": 1,
          "identity_relation": identity, "changed_relation": relation,
          "locality": {k: asdict(SparseCSSCode.from_packed(v).locality)
                       for k, v in (("source", source), ("target", target))}})
    failed = []

    def record(row):
        emit(row)
        if row["status"] != "complete":
            failed.append({"case": row["case"], "p": row["p"], "seed": row["seed"]})

    record(observe("identity", source, baseline, identity, .05, 196613, identity_trials,
                   osd_bits=args.osd_bits))
    for label, fixture in fixtures.items():
        record(observe(label, source, target, relation, 0., 0, 1,
                       osd_bits=args.osd_bits, fixed_word=fixture["word"], expected=fixture["expected"]))
    for p, seed in zip(PROBABILITIES, seeds, strict=True):
        record(observe("mixed_generators", source, target, relation, p, seed, trials, osd_bits=args.osd_bits))
    stable = runtime == runtime_provenance() and script_sha256 == sha256(Path(__file__).read_bytes()).hexdigest()
    emit({"kind": "summary", "failed_conditions": failed, "source_stable": stable,
          "valid_campaign": stable and not failed})
    return 0 if stable and not failed else 2


if __name__ == "__main__":
    raise SystemExit(main())
