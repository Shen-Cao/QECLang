"""Matched physical-error trials on two verified equivalent binary CSS presentations."""
from dataclasses import asdict, dataclass, fields
from hashlib import sha256
import json
from math import isfinite
from numbers import Real
from random import Random

from qeclang.algebra import SparseBinaryMatrix
from qeclang.algebra.binary import set_bits
from qeclang.analysis.certificate_io import presentation_fingerprint
from qeclang.analysis.frames import CSSLogicalFrame
from qeclang.archive.permutation_relation import METRIC_SCHEMA
from qeclang.codes import CSSCode, same_css_presentation
from qeclang.provenance import runtime_provenance
from qeclang.transforms import permute_qubits
from qeclang.workflow.relations import check_relation
from qeclang.workflow.row_equivalence import row_equivalence_work, verify_row_equivalence
from .belief_propagation import CSSBPDecoder
from .paired_stats import paired_failure_statistics
from .simulation import (_classify_css_residual, _sample_depolarizing_error,
                         _validated_css_correction, wilson_interval)


_OUTCOMES = ("success", "decoder_failure", "logical_failure")
_STREAM_FORMAT = "qeclang.paired_pauli_stream.v1"


class PairedDecodingLimitExceeded(ValueError):
    """A pre-sampling resource limit prevented the fixed-size experiment."""


@dataclass(frozen=True)
class PairedDecodingLimits:
    """Count limits for a fixed-size paired experiment.

    Checks and edges apply per presentation and sector. Relation bits cover
    packed source relabeling, including its commutation check. Relation work
    bounds the row-equivalence proxy and map indices bound all four maps
    jointly. Frame bits and validation work use CSSLogicalFrame.from_packed's
    budgets. Site draws count trials times qubits. OSD bits are per native
    sector fallback. These counters exclude object overhead and wall time.
    """
    max_qubits: int = 4096
    max_checks: int = 4096
    max_edges: int = 100_000
    max_relation_bits: int = 8_000_000
    max_relation_work: int = 1_000_000
    max_map_indices: int = 100_000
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
        raise PairedDecodingLimitExceeded(f"paired decoding exceeds {name} (requires {amount})")


def _check_inputs(source, target, probability, trials, seed, iterations, confidence, limits):
    if not isinstance(source, CSSCode) or not isinstance(target, CSSCode):
        raise TypeError("paired decoding requires two packed CSSCode presentations")
    if not isinstance(limits, PairedDecodingLimits):
        raise TypeError("limits must be PairedDecodingLimits")
    if source.n != target.n:
        raise ValueError("paired presentations must have equal physical widths")
    if (isinstance(probability, bool) or not isinstance(probability, Real)
            or not 0 <= probability <= 1 or not isfinite(probability)):
        raise ValueError("physical error probability must be finite and in [0, 1]")
    if type(seed) is not int or type(iterations) is not int or iterations < 0:
        raise ValueError("seed must be an integer and iterations a nonnegative integer")
    if type(trials) is not int or not 1 <= trials <= 2**53 - 1:
        raise ValueError("trials must be a positive integer representable in binary64")
    if type(confidence) not in (int, float) or not 0 < confidence < 1 or not isfinite(confidence):
        raise ValueError("confidence must be finite and strictly between zero and one")
    _bound(trials, limits, "max_trials")
    _bound(iterations, limits, "max_iterations")
    _bound(source.n, limits, "max_qubits")
    _bound(source.n * trials, limits, "max_site_draws")
    wilson_interval(0, trials, confidence)
    for code in (source, target):
        for checks in (code.hx, code.hz):
            _bound(checks.nrows, limits, "max_checks")
            _bound(checks.nnz, limits, "max_edges")
    mx, mz = source.hx.nrows, source.hz.nrows
    _bound((mx + mz) * source.n + mx * mz, limits, "max_relation_bits")
    _bound((mx + mz) * source.n + 2 * source.n**2, limits, "max_frame_bits")


def _relabel_word(word, permutation):
    return sum(1 << permutation[site] for site in set_bits(word))


@dataclass(frozen=True)
class _CheckedRelation:
    source: str
    target: str
    digest: str
    permutation: tuple[int, ...]
    inverse: tuple[int, ...]
    # In sector order Hx, Hz, each with its own syndrome-bit width.
    forward: tuple[SparseBinaryMatrix, SparseBinaryMatrix]
    reverse: tuple[SparseBinaryMatrix, SparseBinaryMatrix]

    def check_syndromes(self, source, target):
        for old, new, forward, reverse in zip(source, target, self.forward, self.reverse):
            if forward.matvec(old) != new or reverse.matvec(new) != old:
                raise ArithmeticError("paired physical syndromes violate the checked row maps")


def _checked_relation(source, target, relation, limits):
    keys = {"schema", "source", "target", "permutation", "maps"}
    if (type(relation) is not dict or len(relation) != len(keys) or set(relation) != keys
            or relation["schema"] != METRIC_SCHEMA):
        raise ValueError(f"paired decoding requires a {METRIC_SCHEMA} record")
    if (relation["source"] != presentation_fingerprint(source)
            or relation["target"] != presentation_fingerprint(target)):
        raise ValueError("metric relation fingerprints must match the ordered presentations")
    sites = relation["permutation"]
    if (type(sites) is not list or len(sites) != source.n
            or any(type(site) is not int or not 0 <= site < source.n for site in sites)
            or len(set(sites)) != source.n):
        raise ValueError("metric relation permutation must be a physical-site bijection")
    permutation = tuple(sites)
    inverse = [0] * source.n
    for old, new in enumerate(permutation):
        inverse[new] = old
    maps = relation["maps"]
    src = (source.hx.nrows, source.hz.nrows)
    dst = (target.hx.nrows, target.hz.nrows)
    work = row_equivalence_work(source, target, maps)
    _bound(sum(len(row) for rows in maps.values() for row in rows), limits, "max_map_indices")
    _bound(work, limits, "max_relation_work")
    moved = permute_qubits(source, permutation)
    check_relation("css.permute", source, moved, {"permutation": permutation})
    verify_row_equivalence(moved, target, maps)
    forward = tuple(SparseBinaryMatrix.from_supports(maps[k + "_forward"], width)
                    for k, width in zip(("x", "z"), src))
    reverse = tuple(SparseBinaryMatrix.from_supports(maps[k + "_reverse"], width)
                    for k, width in zip(("x", "z"), dst))
    canonical = json.dumps(relation, sort_keys=True, separators=(",", ":")).encode("ascii")
    return _CheckedRelation(relation["source"], relation["target"], sha256(canonical).hexdigest(),
                            permutation, tuple(inverse), forward, reverse)


def _prepare_decoder(code, decoder, probability, iterations, limits):
    if decoder is None:
        marginal = 2 * probability / 3
        decoder = CSSBPDecoder(code, marginal, marginal, max_iterations=iterations,
                               fallback="osd0", max_osd_bits=limits.max_osd_bits,
                               max_variables=limits.max_qubits, max_checks=limits.max_checks,
                               max_edges=limits.max_edges)
    if not same_css_presentation(getattr(decoder, "code", None), code):
        raise ValueError("each decoder must target its exact CSS presentation")
    decode = getattr(decoder, "decode", None)
    name = getattr(decoder, "name", None)
    configuration = getattr(decoder, "configuration", None)
    if not callable(decode) or not isinstance(name, str) or not name:
        raise ValueError("each decoder requires decode(sx, sz) and a nonempty name")
    if not isinstance(configuration, dict):
        raise ValueError("decoder configuration must be a JSON-compatible dictionary")
    configuration = json.loads(json.dumps(configuration, allow_nan=False))
    return decode, {"name": name, "configuration": configuration}


def _words(x, z):
    return {"x": hex(x), "z": hex(z)}


def _arm_example(outcome, syndrome, correction, source_correction, x, z):
    return {"outcome": outcome, "syndrome": {"sx": hex(syndrome[0]), "sz": hex(syndrome[1])},
            "validated_correction": None if correction is None else _words(*correction),
            "source_frame_residual": None if source_correction is None else
            _words(x ^ source_correction[0], z ^ source_correction[1])}


def simulate_paired_css_memory(source, target, relation, probability, *, trials, seed,
                               iterations=20, confidence=0.95, limits=PairedDecodingLimits(),
                               source_decoder=None, target_decoder=None) -> dict:
    """Compare binary CSS decoders on one fixed-size IID depolarizing stream.

    The input relation is oriented source to target with old-to-new physical
    indices. Every trial verifies both actual perfect syndromes against the
    supplied maps. Valid target corrections return to source coordinates for
    exact logical testing in one complete source frame.

    Optional deterministic, memoryless decoders follow the simulate_css_memory
    protocol. Each arm is invoked once per trial, without caching. Custom
    decoder work is caller-controlled. A decoder refusal or an invalid
    correction is a decoder failure. Exceptions abort the experiment.
    Runtime provenance snapshots the installed package sources before sampling.

    first_discordance retains the first trial with one successful arm and one
    failed arm. Its outcomes describe independently checked block recovery.
    Its syndromes and validated corrections use each decoder's local sites
    and checks. Its residuals use source coordinates. Null corrections cover
    both a reported refusal and a rejected correction. All words use hex.

    The stream SHA-256 starts with ASCII "qeclang.paired_pauli_stream.v1\n",
    followed by ASCII "<qubits> <trials>\n". Each trial appends source X then
    Z as unsigned little-endian words of exactly ceil(qubits / 8) bytes.
    """
    _check_inputs(source, target, probability, trials, seed, iterations, confidence, limits)
    probability = float(probability)
    checked = _checked_relation(source, target, relation, limits)
    try:
        frame = CSSLogicalFrame.from_packed(source, max_bits=limits.max_frame_bits,
                                            max_validation_work=limits.max_validation_work)
    except ValueError as error:
        if str(error) == "sparse CSS validation exceeds max_validation_work":
            raise PairedDecodingLimitExceeded(str(error)) from error
        raise
    decode_source, source_policy = _prepare_decoder(source, source_decoder, probability,
                                                     iterations, limits)
    decode_target, target_policy = _prepare_decoder(target, target_decoder, probability,
                                                     iterations, limits)
    provenance = runtime_provenance()
    outcomes = {old: dict.fromkeys(_OUTCOMES, 0) for old in _OUTCOMES}
    first_discordance = None
    rng = Random(seed)
    width = (source.n + 7) // 8
    digest = sha256(f"{_STREAM_FORMAT}\n{source.n} {trials}\n".encode("ascii"))
    for trial in range(trials):
        x, z = _sample_depolarizing_error(rng, source.n, probability)
        digest.update(x.to_bytes(width, "little"))
        digest.update(z.to_bytes(width, "little"))
        tx, tz = _relabel_word(x, checked.permutation), _relabel_word(z, checked.permutation)
        src_syndrome = source.hx.matvec(z), source.hz.matvec(x)
        dst_syndrome = target.hx.matvec(tz), target.hz.matvec(tx)
        checked.check_syndromes(src_syndrome, dst_syndrome)
        src = _validated_css_correction(source, src_syndrome, decode_source(*src_syndrome))
        dst = _validated_css_correction(target, dst_syndrome, decode_target(*dst_syndrome))
        dst_source = None if dst is None else (
            _relabel_word(dst[0], checked.inverse), _relabel_word(dst[1], checked.inverse))
        old = _classify_css_residual(source, x, z, src, logical_frame=frame)
        new = _classify_css_residual(source, x, z, dst_source, logical_frame=frame)
        outcomes[old][new] += 1
        if first_discordance is None and (old == "success") != (new == "success"):
            first_discordance = {
                "trial_index": trial, "source_error": _words(x, z),
                "source": _arm_example(old, src_syndrome, src, src, x, z),
                "target": _arm_example(new, dst_syndrome, dst, dst_source, x, z)}

    arm_outcomes = {"source": {s: sum(outcomes[s].values()) for s in _OUTCOMES},
                    "target": {t: sum(row[t] for row in outcomes.values()) for t in _OUTCOMES}}
    n00 = outcomes["success"]["success"]
    n01 = arm_outcomes["source"]["success"] - n00
    n10 = arm_outcomes["target"]["success"] - n00
    stats = paired_failure_statistics(n00, n01, n10, trials - n00 - n01 - n10,
                                      confidence=confidence)
    return {"schema": "qeclang.paired_css_memory.v1", "source": checked.source,
            "target": checked.target, "relation_sha256": checked.digest,
            "n": source.n, "k": frame.k, "physical_error_probability": probability,
            "noise_model": "iid_site_depolarizing", "syndrome_model": "perfect",
            "stopping_rule": "fixed_trials", "provenance": provenance,
            "sampler": "python.random.Random",
            "logical_analysis": "validated_common_source_frame",
            "seed": seed, "trials": trials, "stream_format": _STREAM_FORMAT,
            "stream_sha256": digest.hexdigest(), "syndrome_pairs_verified": trials,
            "decoders": {"source": source_policy, "target": target_policy},
            "limits": asdict(limits), "outcomes": outcomes, "arm_outcomes": arm_outcomes,
            "statistics": stats, "first_discordance": first_discordance}


__all__ = ["PairedDecodingLimits", "PairedDecodingLimitExceeded", "simulate_paired_css_memory"]
