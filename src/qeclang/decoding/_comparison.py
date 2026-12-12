"""Common sampling contracts for fixed-size two-arm CSS experiments."""
import json
from math import isfinite
from numbers import Real

from qeclang.analysis.frames import CSSLogicalFrame
from qeclang.codes import CSSCode, same_css_presentation
from .belief_propagation import CSSBPDecoder
from .paired_stats import paired_failure_statistics
from .simulation import wilson_interval


_OUTCOMES = ("success", "decoder_failure", "logical_failure")
_STREAM_FORMAT = "qeclang.paired_pauli_stream.v1"


def _check_experiment(source, target, probability, trials, seed, iterations, confidence, limits, bound):
    if not isinstance(source, CSSCode) or not isinstance(target, CSSCode):
        raise TypeError("comparison requires two packed CSSCode presentations")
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
    bound(trials, limits, "max_trials")
    bound(iterations, limits, "max_iterations")
    bound(source.n, limits, "max_qubits")
    bound(source.n * trials, limits, "max_site_draws")
    wilson_interval(0, trials, confidence)
    for code in (source, target):
        for checks in (code.hx, code.hz):
            bound(checks.nrows, limits, "max_checks")
            bound(checks.nnz, limits, "max_edges")


def _validated_frame(code, limits, limit_error):
    try:
        return CSSLogicalFrame.from_packed(code, max_bits=limits.max_frame_bits,
                                           max_validation_work=limits.max_validation_work)
    except ValueError as error:
        if str(error) == "sparse CSS validation exceeds max_validation_work":
            raise limit_error(str(error)) from error
        raise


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


def _summarize(outcomes, trials, confidence):
    arm_outcomes = {"source": {s: sum(outcomes[s].values()) for s in _OUTCOMES},
                    "target": {t: sum(row[t] for row in outcomes.values()) for t in _OUTCOMES}}
    n00 = outcomes["success"]["success"]
    n01 = arm_outcomes["source"]["success"] - n00
    n10 = arm_outcomes["target"]["success"] - n00
    stats = paired_failure_statistics(n00, n01, n10, trials - n00 - n01 - n10,
                                      confidence=confidence)
    return arm_outcomes, stats
