"""Fixed-size memory experiments with independent deterministic replay."""
from qeclang.decoding.matched_audit import audit_matched_trials
from qeclang.decoding.paired_stats import paired_failure_statistics
from qeclang.workflow.json_input import canonical_json
from .model import MemoryPairLimits, admit
from .production import observe
from .receipt import InvalidMemoryPairReceipt, assemble, release, snapshot
from .replay import replay_trials
from .trace import Trace


def run_memory_pair(source, target, request, *, limits=MemoryPairLimits()):
    """Run a strict protocol and produce a compact replay receipt.

    The receipt commits to all trials and decisions. Its digest identifies
    its content. Use check_memory_pair for validation against the intended
    ordered presentations and independently supplied request.
    """
    request = admit(source, target, request, limits)
    result, trace = observe(source, target, request, limits)
    return release(source, target, request, result, trace, limits)


def _statistics(audit, request):
    cells = audit["outcomes"]
    both_ok = cells["success"]["success"]
    source_only = audit["arm_outcomes"]["target"]["success"] - both_ok
    target_only = audit["arm_outcomes"]["source"]["success"] - both_ok
    both_fail = audit["trials"] - both_ok - source_only - target_only
    return paired_failure_statistics(both_ok, target_only, source_only, both_fail,
                                     confidence=request["confidence_ppm"]/1_000_000)


def check_memory_pair(source, target, request, receipt, *, limits=MemoryPairLimits()):
    """Reconstruct the trace and derive paired statistics only after an exact match.

    Replay uses separate native sector solves and row-space classification.
    Local limits govern all work. Neither counts nor solver settings are
    read from the submitted receipt to drive the experiment.
    """
    request = admit(source, target, request, limits)
    encoded = snapshot(source, target, request, receipt, limits)
    trace = Trace()

    def rows():
        for row, left, right in replay_trials(source, target, request, limits):
            trace.add(row, left, right)
            yield row

    audit = audit_matched_trials(source, target, rows(), probability=request["probability_ppm"]/1_000_000,
                                 trials=request["trials"], seed=request["seed"], limits=limits.matched())
    expected = assemble(source, target, request, audit, trace)
    if canonical_json(expected) != encoded:
        raise InvalidMemoryPairReceipt("submitted receipt differs from physical or decoder replay")
    return {**expected, "schema": "qeclang.memory_pair_inspection.v1", "status": "verified",
            "statistics": _statistics(audit, request), "arm_outcomes": audit["arm_outcomes"],
            "logical_analysis": audit["logical_analysis"]}
