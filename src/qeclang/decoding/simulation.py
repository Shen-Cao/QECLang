"""Reproducible ideal-syndrome depolarizing memory experiments."""
from dataclasses import dataclass
import json
from math import sqrt, isfinite
from random import Random
from statistics import NormalDist
from typing import Literal

from qeclang.algebra.binary import validate_vector
from qeclang.analysis.frames import CSSLogicalFrame
from qeclang.codes import CSSCode, SparseCSSCode, same_css_presentation
from .exhaustive import css_decode


@dataclass(frozen=True)
class MemoryExperiment:
    trials: int
    failures: int
    decoder_failures: int
    logical_failures: int
    physical_error_probability: float
    seed: int
    failure_rate: float
    confidence: float
    confidence_interval: tuple[float, float]
    distinct_syndromes: int
    decoder_name: str
    decoder_configuration: dict
    logical_analysis: str = "exact_row_space"


def wilson_interval(failures: int, trials: int,
                    confidence: float = 0.95) -> tuple[float, float]:
    """Two-sided Wilson score interval for independent Bernoulli trials."""
    if (type(trials) is not int or type(failures) is not int
            or not 0 <= failures <= trials or trials == 0):
        raise ValueError("require integer 0 <= failures <= trials and trials > 0")
    if not isfinite(confidence) or not 0 < confidence < 1:
        raise ValueError("confidence must lie strictly between zero and one")
    z = -NormalDist().inv_cdf((1 - confidence) / 2)
    p = failures / trials
    denom = 1 + z * z / trials
    center = (p + z * z / (2 * trials)) / denom
    radius = z * sqrt(p * (1 - p) / trials + z * z / (4 * trials * trials)) / denom
    lower = 0.0 if failures == 0 else max(0.0, center - radius)
    upper = 1.0 if failures == trials else min(1.0, center + radius)
    return lower, upper


def _validated_css_correction(code: CSSCode | SparseCSSCode, syndrome: tuple[int, int],
                              correction) -> tuple[int, int] | None:
    """Snapshot both correction words if they match the observed syndrome."""
    if getattr(correction, "success", None) is not True:
        return None
    try:
        x = validate_vector(correction.x.error, code.n, "X correction")
        z = validate_vector(correction.z.error, code.n, "Z correction")
    except (AttributeError, ValueError):
        return None
    if (code.hx.matvec(z), code.hz.matvec(x)) != syndrome:
        return None
    return x, z


def _classify_css_residual(code: CSSCode | SparseCSSCode, x_error: int, z_error: int,
                           validated: tuple[int, int] | None, *,
                           logical_frame: CSSLogicalFrame | None = None
                           ) -> Literal["decoder_failure", "logical_failure", "success"]:
    """Classify a syndrome-validated correction in the physical error's coordinates.

    The caller supplies the packed code or a complete matching logical frame.
    A validated correction has the same syndrome as the physical error, so
    logical parities suffice for the frame test.
    """
    if validated is None:
        return "decoder_failure"
    x, z = x_error ^ validated[0], z_error ^ validated[1]
    if logical_frame is None:
        trivial = code.hx.contains(x) and code.hz.contains(z)
    else:
        trivial = (logical_frame.z_logicals.matvec(x) == 0
                   and logical_frame.x_logicals.matvec(z) == 0)
    return "success" if trivial else "logical_failure"


def _sample_depolarizing_error(rng: Random, n: int, probability: float) -> tuple[int, int]:
    """Sample one physical Pauli in site order using independent depolarizing noise."""
    x = z = 0
    for i in range(n):
        if rng.random() < probability:
            label = rng.randrange(1, 4)
            x |= (label & 1) << i
            z |= (label >> 1) << i
    return x, z


def simulate_css_memory(code: CSSCode | SparseCSSCode, probability: float, *, trials: int,
                        seed: int, max_weight: int | None = None,
                        max_candidates_per_sector: int = 1_000_000,
                        confidence: float = 0.95, decoder=None,
                        logical_frame: CSSLogicalFrame | None = None) -> MemoryExperiment:
    """IID site noise I:(1-p), X:p/3, Y:p/3, Z:p/3; perfect syndromes.

    Decoder failures count as memory failures and are separately reported.
    This finite-block experiment is not a threshold estimate. Correction
    outcomes are cached by syndrome; budgets apply per distinct syndrome.

    An optional reusable decoder must provide ``code``, ``decode(sx, sz)``, a
    string ``name``, and a JSON-compatible ``configuration`` dictionary. It must
    target this exact CSS check presentation. A correction must return
    ``success=True`` and ``x.error``/``z.error`` words matching the syndrome.
    Its complete supplied configuration is recorded;
    max_weight and max_candidates_per_sector apply only to the default exhaustive
    decoder. Custom decoders must be deterministic for syndrome caching.
    SparseCSSCode requires a matching validated ``logical_frame`` and an explicit
    decoder. A frame replaces repeated row-space membership with exact syndrome
    and logical parity tests, without implicit packed lowering. Alternatively,
    use an explicitly lowered CSSCode with the same sparse decoder.
    """
    if not isinstance(code, (CSSCode, SparseCSSCode)):
        raise TypeError("logical-success simulation requires a CSSCode or SparseCSSCode")
    if logical_frame is not None:
        if not isinstance(logical_frame, CSSLogicalFrame) or not logical_frame.matches(code):
            raise ValueError("logical_frame must be a validated frame matching the CSS presentation")
        logical_analysis = "validated_logical_frame"
    elif isinstance(code, SparseCSSCode):
        raise ValueError("sparse logical-success simulation requires a validated logical_frame "
                         "or explicit packed analysis via sparse_code.to_packed(max_bits=...)")
    else:
        logical_analysis = "exact_row_space"
    if isinstance(code, SparseCSSCode) and decoder is None:
        raise ValueError("sparse simulation requires an explicit decoder such as CSSBPDecoder")
    if not isfinite(probability) or not 0 <= probability <= 1:
        raise ValueError("probability must be finite and in [0, 1]")
    if type(seed) is not int:
        raise ValueError("seed must be an integer")
    wilson_interval(0, trials, confidence)
    if decoder is None:
        from qeclang.analysis.distance import _limits
        _limits(code.n, max_weight, max_candidates_per_sector)
        decoder_name = "css_minimum_weight"
        configuration = {"max_weight": max_weight,
                         "max_candidates_per_sector": max_candidates_per_sector}
        def decode(sx, sz):
            return css_decode(code, sx, sz, max_weight=max_weight,
                              max_candidates_per_sector=max_candidates_per_sector)
    else:
        decoder_code = getattr(decoder, "code", None)
        if not same_css_presentation(decoder_code, code):
            raise ValueError("decoder must target the same CSS check presentation")
        decode = getattr(decoder, "decode", None)
        decoder_name = getattr(decoder, "name", None)
        configuration = getattr(decoder, "configuration", None)
        if not callable(decode) or not isinstance(decoder_name, str) or not decoder_name:
            raise ValueError("decoder requires decode(sx, sz) and a nonempty name")
        if not isinstance(configuration, dict):
            raise ValueError("decoder configuration must be a JSON-compatible dictionary")
    # Snapshot provenance so later decoder mutations cannot change the experiment.
    configuration = json.loads(json.dumps(configuration, allow_nan=False))
    rng = Random(seed)
    cache = {}
    logical_failures = decoder_failures = 0
    for _ in range(trials):
        x, z = _sample_depolarizing_error(rng, code.n, probability)
        key = code.hx.matvec(z), code.hz.matvec(x)
        if key not in cache:
            cache[key] = _validated_css_correction(code, key, decode(*key))
        outcome = _classify_css_residual(code, x, z, cache[key], logical_frame=logical_frame)
        if outcome == "decoder_failure":
            decoder_failures += 1
        elif outcome == "logical_failure":
            logical_failures += 1
    failures = logical_failures + decoder_failures
    return MemoryExperiment(trials, failures, decoder_failures, logical_failures,
                            probability, seed, failures / trials, confidence,
                            wilson_interval(failures, trials, confidence), len(cache),
                            decoder_name, configuration, logical_analysis)
