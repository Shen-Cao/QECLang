"""Necessary historical policy checks on an independently admitted score."""
from dataclasses import asdict, fields

from qeclang.workflow.budget import Ledger
from qeclang.workflow.json_input import JSONLimits, canonical_json, measure_json_data
from qeclang.workflow.low_weight_payload import BRANCH_SCHEMA


def _require(condition, reason):
    if not condition:
        raise ValueError(f"historical assessment policy: {reason}")


def _selected_proofs(score, limits):
    literal = score["code"]
    n, mx, mz = literal["n"], len(literal["hx"]), len(literal["hz"])
    proofs = {}
    for node in score["program"]["nodes"]:
        if node["op"] != "css.import_exclusion":
            continue
        proof = node["params"]["record"]
        sector = proof["sector"]
        _require(sector not in proofs and proof["status"] == "excluded",
                 "the assessment selects at most one completed exclusion per sector")
        branch = proof["schema"] == BRANCH_SCHEMA
        _require(branch == (limits.exclusion_method == "syndrome_branch")
                 and proof["through"] <= limits.exclusion_through,
                 "selected exclusion exceeds the requested depth or uses a different method")
        _require(not proof.get("permutations"), "representative scoring supplies no symmetry permutations")
        memberships = proof["memberships"]
        indices = sum(len(row["generators"] if branch else row) for row in memberships)
        _require(indices <= limits.max_exclusion_indices, "selected proof exceeds its producer index cap")
        # The producer must visit the opposite checks and physical columns.
        opposite = literal["hz" if sector == "x" else "hx"]
        nnz = sum(map(len, opposite))
        width = max(1, n.bit_length(), len(opposite).bit_length())
        bits = n * (mx + mz)
        if branch:
            minimum_steps = 2*n
        else:
            minimum_steps = n + len(opposite) + nnz
            bits += (3*n + 2*nnz) * width
        _require(bits <= limits.max_exclusion_bits, "selected proof exceeds its producer workspace cap")
        _require(proof["steps"] >= minimum_steps, "selected proof reports less than mandatory traversal")
        proofs[sector] = (proof, indices)
    _require(sum(proof["steps"] for proof, _ in proofs.values()) <= score["exclusion_steps"],
             "selected proof spend exceeds the total reported for all attempts")
    return proofs


def _ledger(score, limits, axis, bits):
    run = score["run"]
    ledger = run["ledger"]
    policy = limits.execution
    expected = Ledger(policy)
    _require(type(ledger) is dict and set(ledger) == {"limits", "used", "peak_requested"}
             and canonical_json(ledger["limits"]) == canonical_json(asdict(policy))
             and run["verify_relations"] is True, "workflow execution policy differs from its declaration")
    used, peaks = ledger["used"], ledger["peak_requested"]
    _require(type(used) is dict and used.keys() == expected.used.keys() and
             type(peaks) is dict and peaks.keys() == expected.peak_requested.keys(),
             "invalid execution ledger counters")
    total = dict.fromkeys(used, 0)
    completed = []
    for step in run["trace"]:
        amounts = step["spent"]
        _require(type(amounts) is dict and amounts.keys() == total.keys(), "invalid step counters")
        for key, value in amounts.items():
            _require(type(value) is int and value >= 0, "invalid step charge")
            total[key] += value
        if step["status"] == "completed":
            completed.append(step)
    _require(canonical_json(used) == canonical_json(total)
             and all(v <= getattr(policy, "max_" + k) for k, v in total.items()),
             "trace charges disagree with cumulative execution limits or counters")
    _require(all(type(v) is int and v >= 0 for v in peaks.values()), "invalid requested payload peaks")
    if run["status"] == "completed":
        _require(all(v <= getattr(policy, "max_" + k) for k, v in peaks.items()),
                 "completed run has an over-budget requested peak")
    if completed:
        _require(axis <= min(peaks["axis"], policy.max_axis)
                 and bits <= min(peaks["matrix_bits"], policy.max_matrix_bits),
                 "completed CSS literal exceeds the execution shape or matrix cap")
    completed_imports = sum(step["op"] == "css.import_witness" for step in completed)
    _require(used["witness_imports"] >= completed_imports,
             "completed witness imports exceed the declared work")
    return completed, used


def _workflow(score, limits, reader_usage):
    code = score["code"]
    n, mx, mz = code["n"], len(code["hx"]), len(code["hz"])
    axis, bits = max(n, mx, mz), n * (mx+mz) + mx*mz
    proofs = _selected_proofs(score, limits)
    completed, used = _ledger(score, limits, axis, bits)
    inspected = limits.inspection
    policy = inspected.artifacts
    json_policy = JSONLimits(**{f.name: getattr(policy, f.name) for f in fields(JSONLimits)})
    size = sum(measure_json_data(artifact, limits=json_policy)
               for artifact in score["run"]["artifacts"].values())
    _require(size == used["artifact_bytes"] and size <= policy.max_bytes,
             "actual retained artifacts conflict with execution or inspection byte accounting")
    if completed:
        _require(axis <= policy.max_axis and bits <= policy.max_matrix_bits,
                 "retained CSS literal exceeds its historical inspection policy")
    completed_ops = {step["node"] for step in completed}
    certs = sum(step["op"] in ("css.import_witness", "css.witness_distance", "css.import_exclusion")
                for step in completed)
    _require(certs <= inspected.max_certificates, "certificate count exceeds its inspection cap")
    for node in score["program"]["nodes"]:
        if node["id"] in completed_ops and node["op"] == "css.import_exclusion":
            _, indices = proofs[node["params"]["record"]["sector"]]
            _require(indices <= min(limits.execution.max_exclusion_indices,
                                    inspected.max_exclusion_indices, policy.max_low_weight_indices),
                     "completed exclusion exceeds execution or inspection index limits")
            _require(n*(mx+mz) <= limits.execution.max_exclusion_bits,
                     "completed exclusion exceeds execution workspace")
    # All usage comes from the independent read just finished, never the saved trace.
    if reader_usage is not None:
        fresh = reader_usage["workflow"]
        _require(fresh["validation_work"] <= policy.max_validation_work and
                 fresh["exclusion_verify_steps"] <= inspected.max_exclusion_verify_steps,
                 "independent inspection charges exceed the historical inspection policy")
        _require(fresh["exclusion_verify_steps"] <= used["exclusion_verify_steps"],
                 "declared execution work falls short of verifying the completed exclusion imports")


def check_wire_policy(lift, score, limits, reader_usage):
    """Compare only sizes, counts and retained evidence in the admitted envelope."""
    spent = score["exclusion_steps"]
    _require(spent <= limits.max_exclusion_steps, "total exclusion spend exceeds its allowance")
    n = lift.n
    mx, mz = lift.check_counts
    produced_rank = any(c is not None for c in score["rank_certificates"].values())
    if produced_rank or spent or score["program"] is not None:
        rows = sum(m+n+2*min(m, n) for m in (mx, mz))
        bits = sum(m*n+2*min(m, n)*(m+n) for m in (mx, mz))
        _require(rows <= limits.max_rank_rows and bits <= limits.max_rank_bits,
                 "rank production exceeds its aggregate rank row or bit limit")
    if spent or score["program"] is not None:
        _require(8*n*n+2*(mx+mz)*(n+1) <= limits.max_basis_bits,
                 "logical upper-witness production exceeds its basis bit limit")
    if score["program"] is not None:
        _workflow(score, limits, reader_usage)
