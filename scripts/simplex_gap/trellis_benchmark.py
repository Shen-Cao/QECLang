"""Check mixed-slice trellis minima, ties, logical classes and quota fallbacks."""
import argparse
from hashlib import sha256
import json
from random import Random
from time import process_time_ns

from qeclang.constructions import simplex_repetition
from qeclang.decoding.simplex import decode_simplex, decode_simplex_trellis
from qeclang.workflow.json_input import canonical_json
from .benchmark import _provenance
from .decode_benchmark import _verify
from .projection_oracle import oracle
from .transition_oracle import transition_oracle


def _compare(m, b, syndrome):
    code = simplex_repetition(m, b)
    before = decode_simplex(m, syndrome, b)
    start = process_time_ns()
    result = decode_simplex_trellis(m, syndrome, b)
    middle = process_time_ns()
    reference = transition_oracle(m, syndrome, b)
    end = process_time_ns()
    _verify(code, syndrome, result)
    minimum = result["minimum_weight"]
    if not before["lower_bound"] <= minimum <= before["upper_bound"]:
        raise ArithmeticError("minimum outside projection interval")
    for key in ("minimum_weight", "logical_classes", "multiplicity", "optimal_labels"):
        if result[key] != reference[key]:
            raise ArithmeticError(f"inconsistent {key} between transition solvers")
    return {"m": m, "length": b, "n": code.n, "syndrome": syndrome, "weight": minimum,
            "projection": [before["lower_bound"], before["upper_bound"]],
            "multiplicity": result["multiplicity"], "labels": result["optimal_labels"],
            "trellis_states": result["states"], "trellis_work": result["work"],
            "trellis_payload_bits": result["payload_bits"], "oracle_transitions": reference["transitions"],
            "oracle_words": reference["words"], "trellis_cpu_ns": middle-start,
            "oracle_cpu_ns": end-middle, "solution_sha256": sha256(canonical_json(result).encode()).hexdigest()}


def _mixed():
    """Rebuild the three mixed m=4 examples from the projection benchmark."""
    rng = Random(79_021)
    for _ in range(3):
        rng.randrange(8)
    for _ in range(33):
        rng.getrandbits(1)
    return [sorted(rng.sample(range(88), 12)) for _ in range(3)]


def _fallback():
    # The 26-bit edge state already exceeds the default trellis limit.
    saved = decode_simplex(5, [0, 2])
    result = decode_simplex(5, [0, 2], method="auto")
    if result.pop("trellis_status") != "budget_exhausted":
        raise ArithmeticError("oversized trellis was not refused")
    reason = result.pop("trellis_reason")
    if result != saved:
        raise ArithmeticError("trellis refusal altered the valid projection")
    return {"m": 5, "reason": reason, "projection": saved}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke", action="store_true")
    smoke = parser.parse_args(argv).smoke
    start = _provenance()
    tiny = [(2, 2), (2, 3), (2, 4), (3, 2)]
    comparisons = [(2, 3, [0, 2]), (3, 128, list(range(0, 256, 2)))]
    if not smoke:
        comparisons.extend((4, 8, syndrome) for syndrome in _mixed())

    def emit(kind, **fields):
        print(json.dumps({"schema": "qeclang.simplex_trellis_campaign.v1", "kind": kind, **fields},
                         sort_keys=True, allow_nan=False), flush=True)

    try:
        emit("protocol", smoke=smoke, cases=tiny, comparisons=comparisons, **start)
        for m, b in tiny:
            report = oracle(m, b)
            if report["trellis_exact"] != report["syndromes"]:
                raise ArithmeticError("incomplete physical oracle sweep")
            emit("physical", result=report)
        for case in comparisons:
            emit("transition", **_compare(*case))
        emit("fallback", **_fallback())
        if start != _provenance():
            raise ValueError("sources changed during campaign")
        emit("summary", valid_campaign=True, physical=len(tiny), transitions=len(comparisons))
        return 0
    except (ValueError, ArithmeticError, TypeError, OSError) as exc:
        emit("summary", valid_campaign=False, reason=str(exc)[:512])
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
