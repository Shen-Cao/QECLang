"""Execute, inspect, replay and retrieve cyclic proofs without physical expansion."""
from collections import Counter
from dataclasses import asdict, replace
from hashlib import sha256
import json
from pathlib import Path

from benchmark_binomial_distance import forbid_physical_lowering, require
from cyclic_quotient.publications import PRIMARY, PUBLISHED
from cyclic_quotient.verification import timed
from cyclic_workflow.proofs import LOW, ORBIT, bases, prepare
from qeclang.archive import ArchiveLimits, ArchiveRefused, InMemoryEvidenceStore, publish, retrieve
from qeclang.constructions.records import canonical_json, fingerprint
from qeclang.provenance import runtime_provenance
from qeclang.workflow import CyclicExecutionLimits, CyclicInspectionLimits, Program, execute, inspect_run, replay
from qeclang.workflow.cyclic.builder import cyclic_program
from qeclang.workflow.import_artifact import ImportLimits


SCHEMA = "qeclang.cyclic_workflow_campaign.v1"
EXECUTION = CyclicExecutionLimits(max_axis=0, max_matrix_bits=0, max_candidates=0, max_exclusion_steps=0)
READER = CyclicInspectionLimits(artifacts=ImportLimits(max_axis=0, max_matrix_bits=0))
ARCHIVE = ArchiveLimits(inspection=replace(READER, max_lift_degree=450, max_cyclic_algebra_steps=100_000,
                                           max_cyclic_transitions=10_000, max_exclusion_verify_steps=1_000))


def _archive(row, program, run, inspection):
    store = InMemoryEvidenceStore()
    saved = timed(row, "publish", publish, program, run, store, limits=ARCHIVE)
    key = saved["bundle_id"]
    restored = timed(row, "retrieve", retrieve, store, key, expected_program=program.fingerprint(), limits=ARCHIVE)
    require(saved["inserted"] and restored["program"] == program.to_dict() and restored["run"] == run,
            "retrieved evidence differs from supplied program or run")
    require(all(r["inspection"]["claims"] == inspection["claims"] for r in (saved, restored)),
            "archive verification changed a scientific claim")
    row["archive"] = {"bundle_id": key, "bytes": store.retained_bytes,
                      "publish_usage": saved["inspection"]["reader_usage"],
                      "retrieve_usage": restored["inspection"]["reader_usage"]}
    if row["copies"] > 1:
        counter = "max_lift_comparison_units"
    elif row["case"] == "orbit15":
        counter = "max_cyclic_transitions"
    elif row["case"] == "no_logicals":
        counter = "max_cyclic_algebra_steps"
    else:
        counter = "max_exclusion_verify_steps"
    strict = replace(ARCHIVE, inspection=replace(ARCHIVE.inspection, **{counter: 0}))
    try:
        timed(row, "limited_retrieve", retrieve, store, key, expected_program=program.fingerprint(), limits=strict)
    except ArchiveRefused as exc:
        review = exc.inspection
        require(review["status"] == "budget_exhausted" and not review["claims"],
                "limited archive reader released an unchecked claim")
        row["refusal"] = {"zero_limit": counter, "inspection": review}
    else:
        raise ValueError("retrieval succeeded under a zero verification allowance")


def observe(preparation, cert, records, lift, factor):
    copies = 4 if factor else 1
    row = {"kind": "source", "case": preparation["case"], "copies": copies, "nanoseconds": Counter(),
           "evidence_sha256": preparation["evidence_sha256"], "status": "error"}
    try:
        doc = timed(row, "build", cyclic_program, lift, cert, records, component_certificate=factor)
        program = timed(row, "parse", Program.from_dict, doc)
        row["program"] = program.to_dict()
        row["program_bytes"] = len(canonical_json(doc).encode())
        run = row["run"] = timed(row, "execute", execute, program, limits=EXECUTION)
        require(run["status"] == "completed" and len(run["outputs"]) == 1, "cyclic program failed")
        require(not any(run["ledger"]["peak_requested"][k] for k in ("axis", "matrix_bits")),
                "symbolic program requested binary expansion")
        review = row["inspection"] = timed(row, "inspect", inspect_run, program, run, limits=READER)
        require(review["status"] == "checked", "scientific inspection failed")
        output, = program.outputs
        claim, = (c for c in review["claims"] if c["node"] == output and c["predicate"] == "cyclic_distance")
        expected = {**preparation["expected"], "source": fingerprint(lift),
                    **{k: copies*v for k, v in cert["claim"].items()}}
        result = row["result"] = run["artifacts"][run["outputs"][output]]["payload"]
        require(all(result[k] == claim[k] == v for k, v in expected.items()),
                "output or inspection differs from child evidence and copy count")
        require(any(c["predicate"] == "logical_dimension" and c["source"] == cert["source"] and
                    c["value"] == cert["claim"]["k"] for c in review["claims"]), "missing child dimension")
        row["replayed"] = timed(row, "replay", replay, program, run, limits=EXECUTION)
        require(row["replayed"], "strict replay mismatch")
        _archive(row, program, run, review)
        row["status"] = "checked"
    except Exception as exc:
        row["reason"] = f"{type(exc).__name__}: {exc}"[:4096]
    return row


def trials(name, spec, k):
    with forbid_physical_lowering():
        preparation, cert, records, cases = prepare(name, spec, k)
    yield preparation
    for lift, factor in cases:
        with forbid_physical_lowering():
            row = observe(preparation, cert, records, lift, factor)
        require(sha256(canonical_json([cert, records]).encode()).hexdigest() == preparation["evidence_sha256"],
                "reused standalone evidence changed during the trial")
        yield row


def main():
    root = Path(__file__).resolve().parent
    files = ("benchmark_cyclic_workflow.py", "cyclic_workflow/proofs.py", "benchmark_binomial_distance.py",
             "cyclic_components/cases.py", "cyclic_quotient/coset_trial.py", "cyclic_quotient/distance_trial.py",
             "cyclic_quotient/publications.py", "cyclic_quotient/verification.py")

    def hashes():
        return {name: sha256((root/name).read_bytes()).hexdigest() for name in files}

    runtime, scripts = runtime_provenance(), hashes()

    def emit(row):
        print(json.dumps({"schema": SCHEMA, "runtime": runtime, "scripts": scripts, **row},
                         allow_nan=False, sort_keys=True))

    emit({"kind": "protocol", "execution": asdict(EXECUTION), "inspection": asdict(READER),
          "archive": asdict(ARCHIVE), "low_weight": asdict(LOW), "orbit": asdict(ORBIT),
          "literature": PRIMARY, "published": PUBLISHED, "shifted_copies": 4, "offsets": [1, 2]})
    counts, failures = Counter(), []
    for name, spec, k in bases():
        try:
            for row in trials(name, spec, k):
                emit(row)
                counts[row["kind"]] += 1
                if row.get("status") == "error":
                    failures.append((name, row["copies"], row["reason"]))
                if "refusal" in row:
                    counts["refusal"] += 1
        except Exception as exc:
            failures.append((name, "setup", f"{type(exc).__name__}: {exc}"[:4096]))
    stable = runtime == runtime_provenance() and scripts == hashes()
    valid = stable and not failures and counts == {"preparation": 8, "source": 16, "refusal": 16}
    emit({"kind": "summary", "counts": counts, "failed": failures, "source_stable": stable, "valid_campaign": valid})
    return 0 if valid else 2


if __name__ == "__main__":
    raise SystemExit(main())
