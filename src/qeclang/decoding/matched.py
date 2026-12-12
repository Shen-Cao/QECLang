"""Matched physical errors on two binary CSS codes of the same length."""
from copy import deepcopy
from dataclasses import asdict, dataclass, fields
from hashlib import sha256
from random import Random

from qeclang.analysis.certificate_io import presentation_fingerprint
from qeclang.provenance import runtime_provenance
from ._comparison import (_OUTCOMES, _STREAM_FORMAT, _check_experiment, _prepare_decoder,
                          _summarize, _validated_frame, _words)
from .simulation import (_classify_css_residual, _sample_depolarizing_error,
                         _validated_css_correction)


class MatchedDecodingLimitExceeded(ValueError):
    """A comparison budget prevented admission of a fixed-size experiment."""


@dataclass(frozen=True)
class MatchedDecodingLimits:
    """Per-arm shape, frame and native decoder limits, with shared error draws.

    Checks, edges, iterations and augmented OSD bits apply to each sector.
    Frame bits and validation work follow CSSLogicalFrame.from_packed.
    A fallback exceeding max_osd_bits counts as a decoder failure.
    Site draws count trials times qubits once across the two arms.
    """
    max_qubits: int = 4096
    max_checks: int = 4096
    max_edges: int = 100_000
    max_frame_bits: int = 8_000_000
    max_validation_work: int = 1_000_000
    max_osd_bits: int = 1_000_000
    max_trials: int = 10_000
    max_iterations: int = 100
    max_site_draws: int = 2_000_000

    def __post_init__(self):
        for field in fields(self):
            value = getattr(self, field.name)
            if type(value) is not int or value < 0:
                raise ValueError(f"{field.name} must be a nonnegative integer")


def _bound(amount, limits, name):
    if amount > getattr(limits, name):
        raise MatchedDecodingLimitExceeded(f"matched decoding exceeds {name} (requires {amount})")


def _check_inputs(source, target, probability, trials, seed, iterations, confidence, limits):
    if not isinstance(limits, MatchedDecodingLimits):
        raise TypeError("limits must be MatchedDecodingLimits")
    _check_experiment(source, target, probability, trials, seed, iterations, confidence, limits, _bound)
    for code in (source, target):
        bits = (code.hx.nrows + code.hz.nrows) * code.n + 2 * code.n**2
        _bound(bits, limits, "max_frame_bits")


def _recover(code, frame, decode, x, z):
    syndrome = code.hx.matvec(z), code.hz.matvec(x)
    correction = _validated_css_correction(code, syndrome, decode(*syndrome))
    outcome = _classify_css_residual(code, x, z, correction, logical_frame=frame)
    return {"outcome": outcome,
            "syndrome": {"sx": hex(syndrome[0]), "sz": hex(syndrome[1])},
            "validated_correction": None if correction is None else _words(*correction),
            "residual": None if correction is None else _words(x ^ correction[0], z ^ correction[1])}


def simulate_matched_css_memory(source, target, probability, *, trials, seed, iterations=20,
                                confidence=0.95, limits=MatchedDecodingLimits(),
                                source_decoder=None, target_decoder=None, observe=None) -> dict:
    """Give the same physical Pauli to two presentations at each IID trial.

    Site i in one block receives the same error as site i in the other.
    No algebraic relation is assumed. Each arm uses its own perfect syndrome,
    correction checks and complete logical frame. The effect is the target
    block failure probability minus the source block failure probability.

    The default policy uses independent binary min-sum BP with marginal 2p/3
    and order-zero OSD fallback. Optional memoryless decoders follow the
    simulate_css_memory protocol. Decoder refusals and rejected corrections
    count as decoder failures. Exceptions abort the experiment.

    The optional observe callback receives each trial once in order. The
    result retains only the first success-vs-failure discordance. The stream
    digest uses the same fixed-width encoding as simulate_paired_css_memory.
    Work and storage of custom decoders and callbacks are caller-controlled.
    """
    _check_inputs(source, target, probability, trials, seed, iterations, confidence, limits)
    if observe is not None and not callable(observe):
        raise TypeError("observe must be callable")
    probability = float(probability)
    left = _validated_frame(source, limits, MatchedDecodingLimitExceeded)
    right = _validated_frame(target, limits, MatchedDecodingLimitExceeded)
    decode_source, source_policy = _prepare_decoder(source, source_decoder, probability, iterations, limits)
    decode_target, target_policy = _prepare_decoder(target, target_decoder, probability, iterations, limits)
    provenance = runtime_provenance()
    outcomes = {old: dict.fromkeys(_OUTCOMES, 0) for old in _OUTCOMES}
    first = None
    rng = Random(seed)
    width = (source.n + 7) // 8
    digest = sha256(f"{_STREAM_FORMAT}\n{source.n} {trials}\n".encode("ascii"))
    for trial in range(trials):
        x, z = _sample_depolarizing_error(rng, source.n, probability)
        digest.update(x.to_bytes(width, "little"))
        digest.update(z.to_bytes(width, "little"))
        src = _recover(source, left, decode_source, x, z)
        dst = _recover(target, right, decode_target, x, z)
        old, new = src["outcome"], dst["outcome"]
        outcomes[old][new] += 1
        row = {"trial_index": trial, "error": _words(x, z), "source": src, "target": dst}
        if first is None and (old == "success") != (new == "success"):
            first = deepcopy(row)
        if observe is not None:
            observe(row)

    arm_outcomes, stats = _summarize(outcomes, trials, confidence)
    return {"schema": "qeclang.matched_css_memory.v1",
            "source": presentation_fingerprint(source), "target": presentation_fingerprint(target),
            "n": source.n, "source_k": left.k, "target_k": right.k,
            "physical_error_probability": probability, "noise_model": "iid_site_depolarizing",
            "syndrome_model": "perfect", "stopping_rule": "fixed_trials", "provenance": provenance,
            "sampler": "python.random.Random", "coupling": "identical_site_errors",
            "logical_analysis": "validated_local_frames", "seed": seed, "trials": trials,
            "stream_format": _STREAM_FORMAT, "stream_sha256": digest.hexdigest(),
            "decoders": {"source": source_policy, "target": target_policy}, "limits": asdict(limits),
            "outcomes": outcomes, "arm_outcomes": arm_outcomes,
            "statistics": stats, "first_discordance": first}


__all__ = ["MatchedDecodingLimits", "MatchedDecodingLimitExceeded", "simulate_matched_css_memory"]
