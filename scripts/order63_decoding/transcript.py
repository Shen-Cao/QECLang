"""Preserve each matched physical trial and the two decoders' sector terminations."""
from collections import Counter
from hashlib import sha256
import json
from time import perf_counter_ns

from qeclang.decoding import CSSBPDecoder
from qeclang.decoding.matched_audit import audit_matched_trials


SCHEMA = "qeclang.order63_shot.v1"
MAX_ROW_BYTES = 16_384
ARMS = ("source", "target")
SECTORS = ("x", "z")
BP_OPTIONS = {"max_iterations": 30, "min_sum_scale": 0.8, "damping": 0.0, "llr_clip": 50.0,
              "fallback": "osd0", "max_variables": 126, "max_checks": 63, "max_edges": 630,
              "max_osd_bits": 63*127}


def _totals():
    return {"calls": 0, "iterations": dict.fromkeys(SECTORS, 0), "status": {s: Counter() for s in SECTORS}}


def _add(totals, observations):
    if type(observations) is not dict or set(observations) != set(SECTORS):
        raise ValueError("missing or unexpected decoder sector")
    for sector in SECTORS:
        part = observations[sector]
        if (type(part) is not dict or set(part) != {"iterations", "status"} or type(part["iterations"]) is not int
                or not 0 <= part["iterations"] <= BP_OPTIONS["max_iterations"] or type(part["status"]) is not str):
            raise ValueError("invalid sector termination")
        totals["iterations"][sector] += part["iterations"]
        totals["status"][sector][part["status"]] += 1


class MeasuredBP(CSSBPDecoder):
    def __init__(self, code, p):
        start = perf_counter_ns()
        super().__init__(code, 2*p/3, 2*p/3, **BP_OPTIONS)
        self.cost = {**_totals(), "construction_ns": perf_counter_ns()-start, "decode_ns": 0}
        self.last = None

    def decode(self, sx, sz):
        self.cost["calls"] += 1
        start = perf_counter_ns()
        try:
            result = super().decode(sx, sz)
        finally:
            self.cost["decode_ns"] += perf_counter_ns()-start
        self.last = {s: {"status": getattr(result, s).status, "iterations": getattr(result, s).iterations}
                     for s in SECTORS}
        _add(self.cost, self.last)
        return result


def _encode(row):
    return (json.dumps(row, sort_keys=True, allow_nan=False, separators=(",", ":"))+"\n").encode("ascii")


class Transcript:
    def __init__(self, stream, decoders):
        self.stream, self.decoders = stream, decoders
        self.count, self.digest = 0, sha256()

    def __call__(self, trial):
        if any(d.cost["calls"] != self.count+1 for d in self.decoders.values()):
            raise ValueError("observation requires one new decoder call per arm")
        row = {"schema": SCHEMA, "trial": trial, "decoding": {arm: d.last for arm, d in self.decoders.items()}}
        line = _encode(row)
        if len(line) > MAX_ROW_BYTES:
            raise ValueError("matched observation exceeds the transcript row limit")
        self.stream.write(line)
        self.digest.update(line)
        self.count += 1


def inspect_file(path, source, target, condition, limits, *, observe=None):
    """Recheck physical trials and reconcile stored termination totals with measured calls.

    An observer receives each full wrapper in order after its physical row
    passes. Whole-file checks finish only when this function returns.
    """
    if observe is not None and not callable(observe):
        raise TypeError("observe must be callable")
    digest = sha256()
    totals = {arm: _totals() for arm in ARMS}

    def rows(stream):
        for _ in range(condition["trials"]):
            line = stream.readline(MAX_ROW_BYTES+1)
            if not line or len(line) > MAX_ROW_BYTES:
                raise ValueError("missing or oversized trial row")
            row = json.loads(line)
            if (type(row) is not dict or row.keys() != {"schema", "trial", "decoding"}
                    or row["schema"] != SCHEMA or _encode(row) != line or type(row["decoding"]) is not dict
                    or set(row["decoding"]) != set(ARMS)):
                raise ValueError("unexpected transcript fields or noncanonical encoding")
            trial, decoding = row["trial"], row["decoding"]
            if condition["case"].startswith("identity") and (
                    trial["source"] != trial["target"] or decoding["source"] != decoding["target"]):
                raise ValueError("identity control differs within a matched trial")
            digest.update(line)
            for arm in ARMS:
                totals[arm]["calls"] += 1
                _add(totals[arm], decoding[arm])
                for part in decoding[arm].values():
                    if part["status"] not in ("converged", "osd0") or (
                            part["status"] == "osd0" and part["iterations"] != BP_OPTIONS["max_iterations"]):
                        raise ValueError("invalid termination for the full OSD0 policy")
                if trial[arm]["validated_correction"] is None:
                    raise ValueError("successful sector statuses require an accepted correction")
            yield trial
            if observe is not None:
                observe(row)

    with path.open("rb") as stream:
        audit = audit_matched_trials(source, target, rows(stream), probability=condition["p"],
                                     trials=condition["trials"], seed=condition["seed"], limits=limits)
        if stream.read(1) or digest.hexdigest() != condition["transcript"]["sha256"]:
            raise ValueError("transcript differs from the observed bytes")
    for arm, observed in totals.items():
        if any(condition["cost"][arm][k] != v for k, v in observed.items()):
            raise ValueError("stored sector terminations differ from measured decoder totals")
    expected = condition["result"]
    if audit["status"] != "checked":
        raise ValueError("matched trial audit did not complete")
    for key in ("source", "target", "n", "source_k", "target_k", "seed", "physical_error_probability",
                "trials", "stream_sha256", "outcomes", "arm_outcomes", "first_discordance"):
        if _encode(audit[key]) != _encode(expected[key]):
            raise ValueError(f"independent transcript audit differs on {key}")
    return audit
