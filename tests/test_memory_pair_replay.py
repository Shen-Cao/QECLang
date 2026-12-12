"""Independent reconstruction of ordered trials and every sector decision."""
import json
from types import SimpleNamespace

import pytest

from qeclang.algebra import BinaryMatrix as M
from qeclang.analysis.frames import CSSLogicalFrame
from qeclang.codes import CSSCode
from qeclang.decoding import BPBranchDecoder, BranchDecoder, CSSBPBranchDecoder, CSSBPDecoder
from qeclang.decoding import matched
from qeclang.decoding.matched_audit import audit_matched_trials
from qeclang.experiments.memory_pair import MemoryPairLimits, check_memory_pair, production, run_memory_pair
from qeclang.experiments.memory_pair.model import admit
from qeclang.experiments.memory_pair.replay import _decision, replay_trials


LIMITS = MemoryPairLimits()
LEFT = CSSCode(M((), 4), M((13, 14), 4))
RIGHT = CSSCode(M((3, 5, 9, 9), 4), M((0,), 4))
SEARCH = {"max_weight": 2, "max_nodes": 24}


def _request(source_code=LEFT, target_code=LEFT, **overrides):
    data = dict(schema="qeclang.memory_pair.v1", probability_ppm=420000, confidence_ppm=950000,
                trials=32, seed=7, iterations=0, osd_bits=80, source=None, target=SEARCH)
    return admit(source_code, target_code, {**data, **overrides}, LIMITS)


class _Decisions:
    def __init__(self, code, request, branch):
        p = 2 * (request["probability_ppm"] / 1_000_000) / 3
        decoder = CSSBPDecoder if branch is None else CSSBPBranchDecoder
        self.inner = decoder(code, p, p, max_iterations=request["iterations"], fallback="osd0",
                             max_osd_bits=request["osd_bits"], **(branch or {}))
        self.code, self.name, self.configuration = code, self.inner.name, self.inner.configuration
        self.records = []

    def decode(self, sx, sz):
        result = self.inner.decode(sx, sz)
        trace = {}
        for name in ("x", "z"):
            part = getattr(result, name)
            bp = getattr(part, "baseline", part)
            search = getattr(part, "search", None)
            trace[name] = dict(bp_status=bp.status, bp_error=None if bp.error is None else hex(bp.error),
                               iterations=bp.iterations, replaced=getattr(part, "replaced", False),
                               search=None if search is None else dict(
                                   status=search.status, nodes=search.nodes, weight=search.weight,
                                   error=None if search.error is None else hex(search.error)))
        self.records.append(trace)
        return result


@pytest.mark.parametrize("settings", [
    {}, dict(source=SEARCH, target=None, iterations=3), dict(source=SEARCH, target=SEARCH, osd_bits=0),
    dict(source=dict(SEARCH, max_nodes=0), target=dict(SEARCH, max_weight=0)),
    dict(probability_ppm=0), dict(probability_ppm=1_000_000, iterations=2),
])
def test_different_presentations_match_direct_observations_without_producer_calls(settings, monkeypatch):
    request = _request(LEFT, RIGHT, **settings)
    decoders = [_Decisions(code, request, request[name]) for code, name in ((LEFT, "source"), (RIGHT, "target"))]
    sampling = dict(probability=request["probability_ppm"] / 1_000_000,
                    trials=request["trials"], seed=request["seed"])
    rows = []
    result = matched.simulate_matched_css_memory(LEFT, RIGHT, **sampling, iterations=request["iterations"],
                                                source_decoder=decoders[0], target_decoder=decoders[1],
                                                observe=rows.append)
    receipt = run_memory_pair(LEFT, RIGHT, request)

    def forbid(*args, **kwargs):
        pytest.fail("replay called the producer, hybrid policy or frame builder")

    for obj, name in ((production, "observe"), (production._Arm, "decode"),
                      (matched, "_sample_depolarizing_error"), (matched, "_recover"),
                      (CSSLogicalFrame, "from_packed"), (BPBranchDecoder, "decode"),
                      (CSSBPBranchDecoder, "decode")):
        monkeypatch.setattr(obj, name, forbid)
    reconstructed = list(replay_trials(LEFT, RIGHT, request, LIMITS))
    expected = list(zip(rows, decoders[0].records, decoders[1].records, strict=True))
    assert json.dumps(reconstructed, sort_keys=True) == json.dumps(expected, sort_keys=True)
    audit = audit_matched_trials(LEFT, RIGHT, (row for row, _, _ in reconstructed), **sampling)
    assert audit["outcomes"] == result["outcomes"] and audit["stream_sha256"] == result["stream_sha256"]
    assert check_memory_pair(LEFT, RIGHT, request, receipt)["status"] == "verified"


def test_missing_osd_decision_can_be_rescued_or_remain_unaccepted():
    request = _request(osd_bits=0)
    rows = list(replay_trials(LEFT, LEFT, request, LIMITS))
    rescued = [(row, a, b) for row, a, b in rows if a["x"]["bp_status"] == "fallback_limit"]
    assert rescued
    for row, a, b in rescued:
        assert a["x"]["bp_error"] is None and a["x"]["search"] is None
        assert row["source"]["outcome"] == "decoder_failure" and row["source"]["residual"] is None
        assert b["x"]["replaced"] and b["x"]["search"]["status"] == "found"
        assert row["target"]["validated_correction"]["x"] == b["x"]["search"]["error"]
    capped = _request(osd_bits=0, target=dict(SEARCH, max_nodes=0))
    for row, left, right in replay_trials(LEFT, LEFT, capped, LIMITS):
        if left["x"]["bp_status"] == "fallback_limit":
            assert right["x"]["search"]["status"] == "budget_exhausted"
            assert not right["x"]["replaced"] and row["target"]["outcome"] == "decoder_failure"


def test_different_equal_weight_choice_does_not_override_baseline():
    code = CSSCode(M((), 5), M((3, 5, 9), 5))
    rows = replay_trials(code, code, _request(code, code), LIMITS)
    ties = [(trial, right["x"]) for trial, _, right in rows if trial["source"]["syndrome"]["sz"] == "0x3"]
    assert ties
    for trial, trace in ties:
        assert trace["bp_error"] == "0x6" and trace["search"]["error"] == "0x9"
        assert not trace["replaced"] and trial["target"]["validated_correction"]["x"] == "0x6"


def test_zero_prior_pins_are_applied_to_a_stalled_sector():
    decoder = BranchDecoder(LEFT.hz, **SEARCH)
    stalled = SimpleNamespace(status="not_converged", error=None, iterations=0)
    word, record = _decision(stalled, decoder, 3, 15)
    assert word is None and record["search"]["status"] == "weight_limit"
    word, record = _decision(stalled, decoder, 3, 0)
    assert word == 4 and record["replaced"]


@pytest.mark.parametrize("bad", ["width", "syndrome", "pinned"])
def test_bad_selected_correction_never_creates_a_residual(bad, monkeypatch):
    def decode(self, sx, sz):
        def part(error):
            return SimpleNamespace(status="converged", iterations=0, error=error)

        word = {"width": 16, "syndrome": int(sz == 0), "pinned": 3 | 4}[bad]
        return SimpleNamespace(x=part(word), z=part(0))

    monkeypatch.setattr(CSSBPDecoder, "decode", decode)
    request = _request(probability_ppm=0 if bad == "pinned" else 420000)
    row, left, right = next(replay_trials(LEFT, LEFT, request, LIMITS))
    assert left == right
    for arm in ("source", "target"):
        assert row[arm]["outcome"] == "decoder_failure"
        assert row[arm]["validated_correction"] is row[arm]["residual"] is None


def test_zero_width_and_output_detachment():
    empty = CSSCode(M((), 0), M((), 0))
    request = _request(empty, empty, target=dict(SEARCH, max_weight=0), trials=2)
    trials = replay_trials(empty, empty, request, LIMITS)
    first, a, b = next(trials)
    first["source"].clear()
    a["x"].clear()
    b.clear()
    last, c, d = next(trials)
    assert c == d and c["x"]["bp_status"] == "converged"
    assert last["trial_index"] == 1 and last["source"]["outcome"] == "success"
    assert list(trials) == []
