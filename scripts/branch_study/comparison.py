"""Paired failure counts from two independently replayed branch-study transcripts."""
from hashlib import sha256
import json
from pathlib import Path
import re

from qeclang.decoding.paired_stats import paired_failure_statistics


MAX_ROW_BYTES = 16_384
_MASK = re.compile(r"0x(?:0|[1-9a-f][0-9a-f]*)")
_LABELS = ("a2_refinement", "target_refinement", "original_codes", "refined_codes")


def _failure(arm):
    if type(arm) is not dict or arm.get("outcome") not in ("success", "logical_failure"):
        raise ValueError("unexpected branch-study outcome")
    return int(arm["outcome"] != "success")


def _read(stream, digest, index):
    line = stream.readline(MAX_ROW_BYTES + 1)
    if not line or len(line) > MAX_ROW_BYTES:
        raise ValueError("missing or oversized branch-study trial")
    try:
        row = json.loads(line.decode("ascii"))
        canonical = json.dumps(row, sort_keys=True, allow_nan=False, separators=(",", ":"))
    except RecursionError as exc:
        raise ValueError("excessive trial nesting") from exc
    if (canonical.encode("ascii") + b"\n" != line or type(row) is not dict
            or row.keys() != {"schema", "trial", "sectors"} or row["schema"] != "qeclang.bp_branch_trial.v1"
            or type(row["sectors"]) is not dict):
        raise ValueError("invalid or noncanonical branch-study row")
    trial = row["trial"]
    if (type(trial) is not dict or trial.keys() != {"trial_index", "error", "source", "target"}
            or type(trial["trial_index"]) is not int or trial["trial_index"] != index):
        raise ValueError("missing or out-of-order matched trial")
    error = trial["error"]
    if (type(error) is not dict or error.keys() != {"x", "z"}
            or any(type(word) is not str or not _MASK.fullmatch(word) for word in error.values())):
        raise ValueError("invalid physical error masks")
    digest.update(line)
    return error, _failure(trial["source"]), _failure(trial["target"])


def compare(a2_path, target_path, *, a2_digest, target_digest, trials, confidence):
    """Summarize refined minus original and target minus A2 on the same physical errors.

    Each digest binds the input to a prior independent replay. The two files
    are streamed in lockstep. No statistics are released before both files
    have the expected length and digest.
    """
    if type(trials) is not int or not 1 <= trials <= 2**53 - 1:
        raise ValueError("expected a positive, exactly representable trial count")
    if type(confidence) not in (float, int) or not 0 < confidence < 1:
        raise ValueError("confidence must lie strictly between zero and one")
    if any(type(d) is not str or not re.fullmatch(r"[0-9a-f]{64}", d) for d in (a2_digest, target_digest)):
        raise ValueError("expected two SHA-256 digests from replay")
    counts = {name: [0, 0, 0, 0] for name in _LABELS}
    a2_hash, target_hash = sha256(), sha256()
    with Path(a2_path).open("rb") as left, Path(target_path).open("rb") as right:
        for index in range(trials):
            error_a, a, refined_a = _read(left, a2_hash, index)
            error_b, b, refined_b = _read(right, target_hash, index)
            if error_a != error_b:
                raise ValueError(f"physical errors differ at trial {index}")
            # Two binary failure indicators index the cells 00, 01, 10, 11.
            counts["a2_refinement"][2*a + refined_a] += 1
            counts["target_refinement"][2*b + refined_b] += 1
            counts["original_codes"][2*a + b] += 1
            counts["refined_codes"][2*refined_a + refined_b] += 1
        if left.read(1) or right.read(1):
            raise ValueError("extra bytes after the declared trial count")
    if a2_hash.hexdigest() != a2_digest or target_hash.hexdigest() != target_digest:
        raise ValueError("transcript digest differs from the audited bytes")
    return {name: paired_failure_statistics(*bins, confidence=confidence) for name, bins in counts.items()}
