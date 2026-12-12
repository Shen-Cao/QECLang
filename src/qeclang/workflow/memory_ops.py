"""Bind an ordered CSS pair to a fixed experiment under a workflow ledger."""
from qeclang.experiments.memory_pair import (
    InvalidMemoryPairReceipt, MemoryPairLimitExceeded, MemoryPairLimits, check_memory_pair, run_memory_pair,
)
from qeclang.experiments.memory_pair.model import _validation, costs
from .json_input import JSONLimitExceeded, canonical_json
from .lift_inspection import InspectionQuota
from .relations import RelationError


def _bound(meter, name, amount, reading):
    if reading:
        if amount > getattr(meter.limits, "max_" + name):
            raise InspectionQuota(f"inspection exceeds max_{name}")
    else:
        meter.bound(name, amount)


def _prepare(codes, request, meter, *, reading, receipt=None):
    """Reserve worst-case work for both arms before any sampling or replay."""
    policy = meter.limits
    axis = policy.artifacts.max_axis if reading else policy.max_axis
    checks = [matrix for code in codes for matrix in (code.hx, code.hz)]
    amounts = {"iterations": request["iterations"], "osd_bits": request["osd_bits"],
               "checks": max(matrix.nrows for matrix in checks),
               "edges": max(matrix.nnz for matrix in checks)}
    if receipt is not None:
        amounts["receipt_bytes"] = len(canonical_json(receipt))
    for name, amount in amounts.items():
        _bound(meter, "memory_" + name, amount, reading)
    usage = costs(*codes, request)
    for name in ("frame_bits", "branch_bits"):
        _bound(meter, "memory_" + name, usage[name], reading)
    meter.charge("memory_trials", request["trials"])
    for name in ("site_draws", "bp_work", "osd_work", "total_nodes"):
        meter.charge("memory_" + name, usage[name])
    # Standalone validation bounds one frame. The workflow accounts for
    # each input separately, including when both arms use the same code.
    meter.charge("memory_validation_work", sum(_validation(code) for code in codes))
    # Charge the actual serialized result below. A producer needs enough
    # temporary space for a complete receipt even when retention is refused.
    wire = max(policy.max_memory_receipt_bytes, MemoryPairLimits.max_receipt_bytes)
    return MemoryPairLimits(max_qubits=axis, max_receipt_bytes=wire,
                            **{k.replace("max_memory_", "max_", 1): v for k, v in vars(policy).items()
                               if k.startswith("max_memory_") and k != "max_memory_receipt_bytes"})


def execute_memory(op, codes, params, ledger):
    request = params["request"]
    supplied = params.get("receipt")
    limits = _prepare(codes, request, ledger, reading=False, receipt=supplied)
    try:
        if op == "css.import_memory_pair":
            check_memory_pair(*codes, request, supplied, limits=limits)
            return supplied
        value = run_memory_pair(*codes, request, limits=limits)
        _bound(ledger, "memory_receipt_bytes", len(canonical_json(value)), False)
        return value
    except InvalidMemoryPairReceipt as exc:
        raise RelationError(str(exc)) from exc
    except MemoryPairLimitExceeded as exc:
        raise JSONLimitExceeded(str(exc)) from exc


def measurement(value):
    return {"scope": "fixed_sample", "predicate": "paired_block_recovery",
            "source": value["source"], "target": value["target"], "receipt_id": value["receipt_id"],
            "trials": value["request"]["trials"], "outcomes": value["outcomes"]}


def inspect_memory(node, codes, refs, value, key, reader):
    """Recompute decisions even for repeated uses of an already admitted artifact."""
    params = node.params
    if node.op == "css.import_memory_pair" and canonical_json(params["receipt"]) != canonical_json(value):
        raise ValueError("memory artifact differs from the program's supplied receipt")
    reader.charge("certificates")
    request = params["request"]
    limits = _prepare(codes, request, reader, reading=True, receipt=value)
    try:
        checked = check_memory_pair(*codes, request, value, limits=limits)
    except MemoryPairLimitExceeded as exc:
        raise InspectionQuota(str(exc)) from exc
    return {"node": node.id, "artifact": key, "inputs": refs, **measurement(checked),
            "statistics": checked["statistics"]}
