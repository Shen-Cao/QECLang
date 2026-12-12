"""Stream an independent audit of matched physical-error and correction records."""
from copy import deepcopy
from hashlib import sha256
from random import Random
import re

from qeclang.algebra.binary import set_bits
from qeclang.analysis.certificate_io import presentation_fingerprint
from ._comparison import _OUTCOMES, _STREAM_FORMAT
from .matched import MatchedDecodingLimitExceeded, MatchedDecodingLimits, _check_inputs


_HEX = re.compile("0x(?:0|[1-9a-f][0-9a-f]*)")


def _fields(value, names):
    if (type(value) is not dict or len(value) != len(names)
            or any(type(key) is not str or key not in names for key in value)):
        raise ValueError(f"expected exact transcript fields {names}")


def _word(text, width):
    if (type(text) is not str or len(text) > 2 + max(1, (width + 3) // 4)
            or not _HEX.fullmatch(text)):
        raise ValueError("expected a bounded canonical lowercase hexadecimal word")
    value = int(text, 16)
    if value.bit_length() > width:
        raise ValueError("transcript word exceeds the presentation width")
    return value


def _pauli(record, n):
    _fields(record, ("x", "z"))
    return _word(record["x"], n), _word(record["z"], n)


def _reduce(word, pivots):
    while word:
        row = pivots.get(word.bit_length())
        if row is None:
            break
        word ^= row
    return word


def _basis(rows):
    pivots = {}
    for row in rows:
        reduced = _reduce(row, pivots)
        if reduced:
            pivots[reduced.bit_length()] = reduced
    return pivots


def _prepare(code, limits):
    # Apply the simulation's per-presentation sparse incidence ceiling before
    # elimination. The input CSSCode already guarantees pairwise commutation.
    hx, hz = code.hx, code.hz
    work = hx.nrows + hz.nrows + hx.nnz + hz.nnz
    if work <= limits.max_validation_work:
        degree = [0] * code.n
        for row in hz.rows:
            for site in set_bits(row):
                degree[site] += 1
        work += sum(degree[i] for row in hx.rows for i in set_bits(row))
    if work > limits.max_validation_work:
        raise MatchedDecodingLimitExceeded("matched audit exceeds max_validation_work")
    return _basis(hx.rows), _basis(hz.rows)


def _sample(rng, n, probability):
    x = z = 0
    for site in range(n):
        if rng.random() < probability:
            label = rng.randrange(1, 4)
            if label in (1, 3):
                x |= 1 << site
            if label in (2, 3):
                z |= 1 << site
    return x, z


def _checks(rows, word):
    return sum(((row & word).bit_count() % 2) << i for i, row in enumerate(rows))


def _arm(code, bases, data, error):
    _fields(data, ("outcome", "syndrome", "validated_correction", "residual"))
    syndrome = data["syndrome"]
    _fields(syndrome, ("sx", "sz"))
    sx, sz = _word(syndrome["sx"], code.hx.nrows), _word(syndrome["sz"], code.hz.nrows)
    x, z = error
    if sx != _checks(code.hx.rows, z) or sz != _checks(code.hz.rows, x):
        raise ValueError("incorrect physical syndrome")
    if data["validated_correction"] is None:
        if data["residual"] is not None:
            raise ValueError("a missing correction cannot have a residual")
        expected = "decoder_failure"
    else:
        cx, cz = _pauli(data["validated_correction"], code.n)
        if sx != _checks(code.hx.rows, cz) or sz != _checks(code.hz.rows, cx):
            raise ValueError("recorded correction has the wrong syndrome")
        rx, rz = _pauli(data["residual"], code.n)
        if (rx, rz) != (x ^ cx, z ^ cz):
            raise ValueError("residual differs from physical error XOR correction")
        logical = _reduce(rx, bases[0]) or _reduce(rz, bases[1])
        expected = "logical_failure" if logical else "success"
    if type(data["outcome"]) is not str or data["outcome"] != expected:
        raise ValueError("outcome differs from checked residual or correction absence")
    return expected


def audit_matched_trials(source, target, rows, *, probability, trials, seed,
                         limits=MatchedDecodingLimits()):
    """Check a complete ordered matched transcript without executing either decoder.

    The seeded Pauli stream, ordered syndromes, supplied corrections, residual
    classes and joint counts are independently checked. A null correction is
    counted as a reported decoder failure. The transcript cannot establish
    why a decoder refused or which implementation produced a correction.
    Invalid or incomplete input raises ValueError. Only the first discordance
    is retained. The caller controls input loading and iterable behavior.
    """
    _check_inputs(source, target, probability, trials, seed, 0, 0.95, limits)
    left, right = _prepare(source, limits), _prepare(target, limits)
    n, probability = source.n, float(probability)
    rng = Random(seed)
    digest = sha256(f"{_STREAM_FORMAT}\n{n} {trials}\n".encode("ascii"))
    width = (n + 7) // 8
    outcomes = {a: dict.fromkeys(_OUTCOMES, 0) for a in _OUTCOMES}
    first = None
    stream = iter(rows)
    missing = object()
    for index in range(trials):
        row = next(stream, missing)
        if row is missing:
            raise ValueError("matched transcript ended before the declared trial count")
        _fields(row, ("trial_index", "error", "source", "target"))
        if type(row["trial_index"]) is not int or row["trial_index"] != index:
            raise ValueError("matched transcript has an out-of-order trial index")
        error = _pauli(row["error"], n)
        if error != _sample(rng, n, probability):
            raise ValueError("physical error differs from the seeded stream")
        for word in error:
            digest.update(word.to_bytes(width, "little"))
        a = _arm(source, left, row["source"], error)
        b = _arm(target, right, row["target"], error)
        outcomes[a][b] += 1
        if first is None and (a == "success") != (b == "success"):
            first = deepcopy(row)
    if next(stream, missing) is not missing:
        raise ValueError("extra rows after the declared trial count")
    counts = {"source": {a: sum(outcomes[a].values()) for a in _OUTCOMES},
              "target": {b: sum(outcomes[a][b] for a in _OUTCOMES) for b in _OUTCOMES}}
    return dict(schema="qeclang.matched_css_memory_audit.v1", status="checked",
                source=presentation_fingerprint(source), target=presentation_fingerprint(target),
                n=n, source_k=n - sum(map(len, left)), target_k=n - sum(map(len, right)),
                physical_error_probability=probability, seed=seed, trials=trials,
                stream_format=_STREAM_FORMAT, stream_sha256=digest.hexdigest(),
                outcomes=outcomes, arm_outcomes=counts, first_discordance=first,
                logical_analysis="exact_row_space", decoder_provenance_verified=False)


__all__ = ["audit_matched_trials"]
