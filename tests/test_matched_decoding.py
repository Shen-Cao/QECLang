from dataclasses import replace
from itertools import product
import json
from types import SimpleNamespace

import pytest

from qeclang.algebra import BinaryMatrix as M
from qeclang.codes import CSSCode
from qeclang.decoding import CSSBPDecoder, matched, simulate_css_memory


def _codes():
    return (CSSCode(M((3,), 4), M((3,), 4)),
            CSSCode(M((12, 12), 4), M((12, 1), 4)))


def _fixed(code, x, z, success=True):
    result = SimpleNamespace(success=success, x=SimpleNamespace(error=x), z=SimpleNamespace(error=z))
    return SimpleNamespace(code=code, name="fixed", configuration={}, decode=lambda sx, sz: result)


def test_local_checks_distinguish_logical_stabilizer_and_invalid_on_the_same_word():
    a, b = _codes()
    for x, z, left, right in ((0, 3, "success", "logical_failure"),
                              (0, 12, "logical_failure", "success"),
                              (3, 0, "success", "decoder_failure"),
                              (0, 1, "decoder_failure", "success"),
                              (1, 1, "decoder_failure", "decoder_failure")):
        result = matched.simulate_matched_css_memory(
            a, b, 0, trials=3, seed=0, source_decoder=_fixed(a, x, z), target_decoder=_fixed(b, x, z))
        assert (result["n"], result["source_k"], result["target_k"]) == (4, 2, 1)
        assert result["outcomes"][left][right] == 3
        for label, expected in (("source", left), ("target", right)):
            assert result["arm_outcomes"][label][expected] == 3
            assert result["statistics"][label]["failures"] == 3 * (expected != "success")
        assert ("relation_sha256" not in result and "k" not in result)


@pytest.mark.parametrize("p", [0., .13, .49, 1.])
def test_marginal_agreement_with_separate_row_space_simulations_and_arm_exchange(p):
    a, b = _codes()
    options = dict(trials=73, seed=-78, confidence=.9875)
    rows = []
    result = matched.simulate_matched_css_memory(a, b, p, iterations=4, observe=rows.append, **options)
    assert json.loads(json.dumps(result, allow_nan=False)) == result
    assert [row["trial_index"] for row in rows] == list(range(73))
    for label, code in (("source", a), ("target", b)):
        decoder = CSSBPDecoder(code, 2*p/3, 2*p/3, max_iterations=4, fallback="osd0")
        oracle = simulate_css_memory(code, p, decoder=decoder, **options)
        assert oracle.logical_analysis == "exact_row_space"
        assert result["statistics"][label]["failures"] == oracle.failures
        assert result["arm_outcomes"][label]["logical_failure"] == oracle.logical_failures
        assert result["arm_outcomes"][label]["decoder_failure"] == oracle.decoder_failures
        assert tuple(result["statistics"][label]["confidence_interval"]) == oracle.confidence_interval
    reverse = matched.simulate_matched_css_memory(b, a, p, iterations=4, **options)
    assert reverse["stream_sha256"] == result["stream_sha256"]
    for old, new in product(result["outcomes"], repeat=2):
        assert result["outcomes"][old][new] == reverse["outcomes"][new][old]
    lo, hi = result["statistics"]["difference_interval"]
    assert reverse["statistics"]["difference_interval"] == [-hi, -lo]


def test_callback_cannot_rewrite_first_discordance_and_refusals_count():
    a, b = _codes()

    def overwrite(row):
        row["source"]["validated_correction"]["x"] = "0x10000"
        row.clear()

    result = matched.simulate_matched_css_memory(
        a, b, 0, trials=8, seed=1, observe=overwrite,
        source_decoder=_fixed(a, 3, 0), target_decoder=_fixed(b, 0, 0, False))
    first = result["first_discordance"]
    assert first["trial_index"] == 0
    assert first["source"]["residual"] == first["source"]["validated_correction"] == {"x": "0x3", "z": "0x0"}
    assert first["target"]["residual"] is first["target"]["validated_correction"] is None
    assert result["statistics"]["joint_counts"]["n01"] == 8
    assert result["statistics"]["difference_target_minus_source"] == 1


def test_invalid_corrections_and_zero_fallback_budget_are_observed():
    a, b = _codes()
    for value in (-1, True, 16, None):
        result = matched.simulate_matched_css_memory(a, b, 0, trials=1, seed=4, source_decoder=_fixed(a, value, 0))
        assert result["outcomes"]["decoder_failure"]["success"] == 1
    result = matched.simulate_matched_css_memory(
        a, a, .4, trials=16, seed=9, iterations=0, limits=matched.MatchedDecodingLimits(max_osd_bits=0))
    assert result["first_discordance"] is None
    assert result["outcomes"]["decoder_failure"]["decoder_failure"] > 0
    assert sum(result["outcomes"][name][name] for name in result["outcomes"]) == 16


def test_zero_length_and_state_arms():
    for n in (0, 3):
        code = CSSCode(M.identity(n), M.zeros(0, n))
        other = CSSCode(M.zeros(0, n), M.zeros(0, n))
        result = matched.simulate_matched_css_memory(code, other, 1., trials=5, seed=25)
        assert (result["source_k"], result["target_k"]) == (0, n)
        assert result["outcomes"]["success"]["logical_failure" if n else "success"] == 5


def test_limits_admit_full_size_on_each_arm_and_fail_before_sampling(monkeypatch):
    a, b = _codes()
    limits = matched.MatchedDecodingLimits(max_qubits=4, max_checks=2, max_edges=4,
                                          max_frame_bits=48, max_validation_work=15,
                                          max_trials=3, max_iterations=4, max_site_draws=12)
    opts = dict(trials=3, iterations=4, seed=13)
    assert matched.simulate_matched_css_memory(a, b, .3, limits=limits, **opts)["trials"] == 3
    monkeypatch.setattr(matched, "Random", lambda seed: pytest.fail("sampled before admission"))
    for field in vars(limits):
        if field == "max_osd_bits":
            continue
        smaller = replace(limits, **{field: getattr(limits, field) - 1})
        with pytest.raises(matched.MatchedDecodingLimitExceeded, match=field):
            matched.simulate_matched_css_memory(a, b, .3, limits=smaller, **opts)
    with pytest.raises(ValueError):
        matched.MatchedDecodingLimits(max_checks=False)
    with pytest.raises(ValueError, match="width"):
        matched.simulate_matched_css_memory(a, CSSCode(M.identity(2), M.zeros(0, 2)), .3, **opts)
    for key, value in (("limits", None), ("target_decoder", _fixed(a, 0, 0)), ("observe", 0),
                       ("confidence", 0), ("trials", True), ("seed", False), ("iterations", -1)):
        with pytest.raises((ValueError, TypeError)):
            matched.simulate_matched_css_memory(a, b, .3, **{**opts, key: value})


def test_callback_failure_aborts():
    def fail(row):
        raise OSError("full transcript volume")

    with pytest.raises(OSError, match="volume"):
        matched.simulate_matched_css_memory(*_codes(), .1, trials=5, seed=1, observe=fail)
