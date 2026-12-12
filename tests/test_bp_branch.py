from itertools import product
import json
from pathlib import Path

import pytest

from qeclang.algebra import BinaryMatrix as M
from qeclang.analysis.frames import CSSLogicalFrame
from qeclang.codes import CSSCode, SparseCSSCode
from qeclang.constructions.records import load
from qeclang.decoding import (BPBranchDecoder, BPDecoder, CSSBPBranchDecoder, CSSBPDecoder,
                               simulate_css_memory)
from qeclang.decoding.matched import simulate_matched_css_memory
from qeclang.decoding.matched_audit import audit_matched_trials


def test_converged_and_inconsistent_bp_outcomes_skip_search(monkeypatch):
    decoder = BPBranchDecoder(M((3, 3), 2), [0, .2], max_weight=2)
    monkeypatch.setattr(decoder.search, "decode", lambda *a, **kw: pytest.fail("unexpected search"))
    result = decoder.decode(3)
    assert result.success and result.error == 2 and result.search is None
    inconsistent = decoder.decode(1)
    assert inconsistent.status == "inconsistent_priors" and not inconsistent.success
    assert inconsistent.search is None and inconsistent.error is None


def test_keep_equal_weight_osd_choice_and_condition_on_hard_priors():
    decoder = BPBranchDecoder(M((7,), 3), [1., .1, .2], max_iterations=0, max_weight=3)
    result = decoder.decode(0)
    assert result.baseline.error == 5 and result.search.error == 3
    assert result.search.weight == 2 and not result.replaced
    assert result.status == "osd0" and result.error == 5


@pytest.mark.parametrize("policy,old", [({"fallback": "none"}, "not_converged"),
                                         ({"max_osd_bits": 0}, "fallback_limit"),
                                         ({}, "osd0")])
def test_search_rescues_or_refines_after_nonconvergence(policy, old):
    decoder = BPBranchDecoder(M((13, 14), 4), max_weight=2, max_iterations=0, **policy)
    result = decoder.decode(3)
    assert result.baseline.status == old
    assert result.success and result.status == "branch" and result.error == 4
    assert result.search.status == "found" and result.replaced


@pytest.mark.parametrize("nodes,weight,status", [(1, 2, "budget_exhausted"), (8, 0, "weight_limit")])
def test_search_limits_retain_valid_baseline_and_expose_failure(nodes, weight, status):
    checks = M((13, 14), 4)
    for fallback in ("osd0", "none"):
        decoder = BPBranchDecoder(checks, max_weight=weight, max_nodes=nodes,
                                  max_iterations=0, fallback=fallback)
        result = decoder.decode(3)
        assert not result.replaced and result.search.status == status
        assert result.error == result.baseline.error and result.status == result.baseline.status
        assert result.success == (fallback == "osd0")


def test_exhaustive_syndromes_preserve_every_accepted_baseline():
    checks = M((0b10110, 0b10101, 0b00011), 5)
    for prior, iters in product(([.1]*5, [1., .9, 0., .2, .3]), (0, 2)):
        original = BPDecoder(checks, prior, max_iterations=iters, fallback="osd0")
        decoder = BPBranchDecoder(checks, prior, max_weight=5, max_iterations=iters)
        for syndrome in range(8):
            decision = decoder.decode(syndrome)
            assert decision.baseline == original.decode(syndrome)
            if decision.baseline.success:
                assert decision.success
                assert decision.error.bit_count() <= decision.baseline.error.bit_count()
            if decision.success:
                assert checks.matvec(decision.error) == syndrome
                assert decision.error & decoder.fixed_mask == decoder.fixed_value


def test_six_flip_recovery_on_exact_ordered_presentation():
    code = load(Path(__file__).parents[1]/"examples/constructions/cyclic_126_30_10.json").lower()
    frame = CSSLogicalFrame.from_packed(code)
    x, z = 0x800000000000000008000000000, 0x500480000000000000000c000000000
    sx, sz = code.hx.matvec(z), code.hz.matvec(x)
    p = 2*.05/3
    baseline = CSSBPDecoder(code, p, p, max_iterations=30, fallback="osd0").decode(sx, sz)
    assert baseline.success and not frame.logical_success(x, z, baseline)
    for presentation in (code, SparseCSSCode.from_packed(code)):
        decoder = CSSBPBranchDecoder(presentation, p, p, max_weight=6, max_iterations=30)
        result = decoder.decode(sx, sz)
        assert result.x.baseline == baseline.x and result.z.baseline == baseline.z
        assert result.x.status == "converged" and result.x.search is None
        assert result.z.status == "branch" and result.z.baseline.error.bit_count() == 24
        assert result.z.search.weight == 6 and result.z.iterations == 30
        assert (result.x.error, result.z.error) == (x, z)
        assert frame.logical_success(x, z, result)
        json.dumps(decoder.configuration, allow_nan=False)


def test_simulator_and_independent_matched_audit():
    checks = M((13, 14), 4)
    code = CSSCode(M.zeros(0, 4), checks)
    decoder = CSSBPBranchDecoder(code, max_iterations=0, max_weight=2)
    options = dict(probability=.15, seed=12, trials=64)
    memory = simulate_css_memory(code, decoder=decoder, **options)
    rows = []
    result = simulate_matched_css_memory(code, code, iterations=0, target_decoder=decoder,
                                         observe=rows.append, **options)
    observed = audit_matched_trials(code, code, rows, **options)
    assert observed["outcomes"] == result["outcomes"]
    assert result["statistics"]["target"]["failures"] == memory.failures
    assert result["outcomes"]["logical_failure"]["success"] > 0


def test_lower_weight_can_change_logical_recovery_in_either_direction():
    code = CSSCode(M.zeros(0, 4), M((13, 14), 4))
    frame = CSSLogicalFrame.from_packed(code)
    original = CSSBPDecoder(code, max_iterations=0, fallback="osd0").decode(0, 3)
    refined = CSSBPBranchDecoder(code, max_iterations=0, max_weight=2).decode(0, 3)
    assert code.hz.matvec(3) == code.hz.matvec(4) == 3
    assert frame.logical_success(3, 0, original) and not frame.logical_success(3, 0, refined)
    assert not frame.logical_success(4, 0, original) and frame.logical_success(4, 0, refined)
