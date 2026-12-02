"""Fixed sparse-branch audits, symmetry controls, and short BB288 resource pilots."""
import argparse
from dataclasses import asdict, replace
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter_ns
from unittest.mock import patch

from qeclang.analysis import syndrome_branch as producer_module
from qeclang.analysis import syndrome_branch_check as reader_module
from qeclang.experiments.published_bb import BB_ASSESSMENT_LIMITS, BB_REGION_LIMITS, audit_published_bb
from qeclang.provenance import runtime_provenance

SCHEMA = "qeclang.syndrome_branch_campaign.v1"
BASE = (
    ("72_no_symmetry", "bb_72", 5, False, 50_000_000),
    ("72_translations", "bb_72", 5, True, 50_000_000),
    ("90_translations", "bb_90", 9, True, 50_000_000),
    ("144_translations", "bb_144", 11, True, 50_000_000),
    ("72_zero_steps", "bb_72", 5, True, 0),
)
PILOTS = (("288_pilot_250k", "bb_288", 15, True, 250_000),
          ("288_pilot_1m", "bb_288", 15, True, 1_000_000))


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def policies(through, steps):
    base = BB_ASSESSMENT_LIMITS
    execution = replace(base.execution, max_exclusion_bits=64_000_000,
                        max_exclusion_indices=1_000_000, max_exclusion_verify_steps=200_000_000,
                        max_artifact_bytes=32_000_000)
    inspection = replace(base.inspection, max_exclusion_verify_steps=100_000_000,
        max_exclusion_indices=1_000_000,
        artifacts=replace(base.inspection.artifacts, max_bytes=32_000_000,
                          max_matrix_bits=64_000_000, max_low_weight_indices=1_000_000),
        record=replace(base.inspection.record, max_bytes=64_000_000))
    return replace(base, exclusion_method="syndrome_branch", exclusion_through=through,
                   max_exclusion_steps=steps, max_exclusion_bits=64_000_000,
                   max_exclusion_indices=1_000_000, execution=execution, inspection=inspection)


def measured_audit(job):
    """Instrument the actual lazy-bound producer/checker calls without changing files."""
    require(type(job) is dict and set(job) == {"name", "case", "through", "translations", "steps"},
            "invalid worker job")
    require(job["case"] in ("bb_72", "bb_90", "bb_144", "bb_288")
            and type(job["through"]) is int and 1 <= job["through"] <= 17
            and type(job["translations"]) is bool and type(job["steps"]) is int
            and 0 <= job["steps"] <= 1_000_000_000, "job exceeds fixed campaign bounds")
    events = []
    original_producer = producer_module.certify_syndrome_branch
    original_reader = reader_module.check_syndrome_branch
    def producer(code, sector, through, **options):
        start = perf_counter_ns()
        record = original_producer(code, sector, through, **options)
        elapsed = perf_counter_ns()-start
        members = record["memberships"]
        events.append({"role": "producer", "sector": sector, "through": through,
            "status": record["status"], "record_id": record["record_id"],
            "steps": record["steps"], "historical_nodes": record["nodes"],
            "distinct_stabilizer_words": len(members) if members is not None else None,
            "generator_indices": sum(len(row["generators"]) for row in members) if members is not None else None,
            "elapsed_nanoseconds": elapsed})
        return record
    def reader(code, record, **options):
        start = perf_counter_ns()
        review = original_reader(code, record, **options)
        events.append({"role": "reader", "sector": record["sector"], "through": record["through"],
            "record_id": record["record_id"], "status": review.status, "steps": review.steps,
            "elapsed_nanoseconds": perf_counter_ns()-start, "reason": review.reason})
        return review
    start = perf_counter_ns()
    try:
        with patch.object(producer_module, "certify_syndrome_branch", producer), \
                patch.object(reader_module, "check_syndrome_branch", reader):
            audit = audit_published_bb(job["case"], limits=policies(job["through"], job["steps"]),
                                       region_limits=BB_REGION_LIMITS, use_translations=job["translations"])
        assessment = audit["assessment"]
        if assessment is not None:
            require(sum(row["steps"] for row in events if row["role"] == "producer")
                    == assessment["work"]["exclusion_steps"], "producer instrumentation missed work")
            execution = assessment["work"]["execution"]
            inspection = assessment["work"]["inspection"]
            expected = ((execution or {}).get("used", {}).get("exclusion_verify_steps", 0)
                        + (inspection or {}).get("exclusion_verify_steps", 0))
            require(sum(row["steps"] for row in events if row["role"] == "reader") == expected,
                    "reader instrumentation missed work")
        return {"status": "observed", "audit": audit, "calls": events,
                "audit_elapsed_nanoseconds": perf_counter_ns()-start}
    except Exception as exception:
        return {"status": "error", "calls": events,
                "error": {"type": type(exception).__name__, "reason": str(exception)[:4096]},
                "audit_elapsed_nanoseconds": perf_counter_ns()-start}


def run_child(job, timeout):
    start = perf_counter_ns()
    try:
        child = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--worker"],
            input=json.dumps(job), text=True, capture_output=True, timeout=timeout, check=False)
        require(child.returncode == 0, child.stderr[:4096] or "worker failed")
        require(len(child.stdout) <= 64_000_000, "worker output exceeds campaign cap")
        result = json.loads(child.stdout)
        require(type(result) is dict, "worker response must be an object")
    except subprocess.TimeoutExpired:
        result = {"status": "timeout", "reason": "child wall-clock cap; no global claim accepted", "calls": []}
    except Exception as exception:
        result = {"status": "error", "calls": [],
                  "error": {"type": type(exception).__name__, "reason": str(exception)[:4096]}}
    return {"kind": "job", "job": job, "worker_timeout_seconds": timeout, "result": result,
            "process_elapsed_nanoseconds": perf_counter_ns()-start}


def summary(rows):
    observations = {}
    for row in rows:
        result = row["result"]
        audit = result.get("audit") or {}
        assessment = audit.get("assessment") or {}
        calls = result["calls"]
        complete = result["status"] == "observed"
        def total(field, role):
            return sum(c[field] for c in calls if c["role"] == role) if complete else None
        observations[row["job"]["name"]] = {
            "worker_status": result["status"], "audit_status": audit.get("status"),
            "interval": assessment.get("pauli"),
            "producer_steps": total("steps", "producer"),
            "historical_producer_nodes": total("historical_nodes", "producer"),
            "producer_nanoseconds": total("elapsed_nanoseconds", "producer"),
            "reader_steps": total("steps", "reader"),
            "reader_nanoseconds": total("elapsed_nanoseconds", "reader"),
            "reader_calls": sum(c["role"] == "reader" for c in calls) if complete else None,
        }
    return {"kind": "summary", "jobs": observations,
            "unexpected_outcomes": any(row["result"]["status"] != "observed"
                                       or row["result"]["audit"]["status"] == "contradiction" for row in rows)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--phase", choices=("base", "pilots", "all"), default="all")
    parser.add_argument("--timeout", type=float, default=55)
    args = parser.parse_args()
    if args.worker:
        try:
            raw = sys.stdin.read(65_537)
            require(len(raw) <= 65_536, "worker request exceeds cap")
            value = measured_audit(json.loads(raw))
        except Exception as exception:
            value = {"status": "error", "calls": [], "error": {
                "type": type(exception).__name__, "reason": str(exception)[:4096]}}
        print(json.dumps(value, sort_keys=True, allow_nan=False))
        return 0
    if not 0 < args.timeout <= 55:
        parser.error("ordinary worker timeout must be finite and at most55 seconds")
    plan = BASE if args.phase == "base" else PILOTS if args.phase == "pilots" else BASE+PILOTS
    runtime = runtime_provenance()
    script_hash = sha256(Path(__file__).read_bytes()).hexdigest()
    rows = [run_child(dict(zip(("name", "case", "through", "translations", "steps"), item)), args.timeout)
            for item in plan]
    result = summary(rows)
    result["source_stable"] = runtime_provenance() == runtime and sha256(Path(__file__).read_bytes()).hexdigest() == script_hash
    result["valid_campaign"] = result["source_stable"] and not result["unexpected_outcomes"]
    for row in rows + [result]:
        print(json.dumps({"schema": SCHEMA, "runtime": runtime, "script_sha256": script_hash,
                          "region_limits_per_sector": asdict(BB_REGION_LIMITS), **row}, sort_keys=True, allow_nan=False))
    return 0 if result["valid_campaign"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
