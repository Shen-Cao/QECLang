from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import json

import pytest

from qeclang.algebra import BinaryMatrix
from qeclang.analysis.frames import CSSLogicalFrame
from qeclang.codes import CSSCode
from qeclang.constructions import steane
from qeclang.decoding import CSSBPBranchDecoder
from qeclang.experiments.memory_pair import (
    InvalidMemoryPairReceipt, MemoryPairLimitExceeded, MemoryPairLimits, check_memory_pair, run_memory_pair,
)
from qeclang.experiments.memory_pair import api
from qeclang.workflow.json_input import canonical_json


def _request(**changes):
    return {"schema": "qeclang.memory_pair.v1", "probability_ppm": 300000, "confidence_ppm": 950000,
            "trials": 24, "seed": 103, "iterations": 0, "osd_bits": 24, "source": None,
            "target": {"max_weight": 3, "max_nodes": 32}, **changes}


def _subjects():
    a = steane()
    return a, CSSCode(a.hx, BinaryMatrix((), 7))


def _resign(record):
    fields = {k: v for k, v in record.items() if k != "receipt_id"}
    signed = b"qeclang.memory_pair_receipt.v1\0" + canonical_json(fields).encode("ascii")
    record["receipt_id"] = sha256(signed).hexdigest()
    return record


def test_detached_integer_receipt_and_separate_limit_policy():
    source, target = _subjects()
    request = _request()
    receipt = run_memory_pair(source, target, request)
    canonical = canonical_json(receipt)
    assert receipt == _resign(deepcopy(receipt))
    assert (receipt["source_k"], receipt["target_k"]) == (1, 4)
    assert "statistics" not in receipt and "probability_ppm" in receipt["request"]
    assert json.loads(canonical, parse_float=lambda _: pytest.fail("unexpected float")) == receipt
    request["target"]["max_weight"] = 0
    assert receipt["request"] == _request()
    tight = MemoryPairLimits(max_trials=24, max_checks=3, max_qubits=7, max_osd_bits=24,
                             max_iterations=0, max_edges=12, max_receipt_bytes=len(canonical))
    assert run_memory_pair(source, target, _request(), limits=tight) == receipt
    result = check_memory_pair(source, target, _request(), receipt, limits=tight)
    assert result["status"] == "verified" and result["logical_analysis"] == "exact_row_space"
    assert result["statistics"]["trials"] == 24
    assert result["receipt_id"] == receipt["receipt_id"]
    result["request"]["seed"] = 0
    assert canonical_json(receipt) == canonical
    smaller = replace(tight, max_receipt_bytes=len(canonical)-1)
    with pytest.raises(MemoryPairLimitExceeded):
        run_memory_pair(source, target, _request(), limits=smaller)
    with pytest.raises(MemoryPairLimitExceeded):
        check_memory_pair(source, target, _request(), receipt, limits=smaller)


def test_incompatible_inputs_rejected_before_replay(monkeypatch):
    a, b = _subjects()
    r = run_memory_pair(a, b, _request())
    monkeypatch.setattr(api, "replay_trials", lambda *args: pytest.fail("started replay"))
    for src, dst, request in ((b, a, _request()), (a, a, _request()), (a, b, _request(seed=104)),
                              (a, b, _request(confidence_ppm=994000)), (a, b, _request(target=None))):
        with pytest.raises(InvalidMemoryPairReceipt):
            check_memory_pair(src, dst, request, r)
    for record in (dict(r, receipt_id="0"*64), dict(r, unknown=1), dict(r, schema="other"),
                   _resign(dict(r, costs={})), _resign(dict(r, source=r["target"]))):
        with pytest.raises(InvalidMemoryPairReceipt):
            check_memory_pair(a, b, _request(), record)
    with pytest.raises(MemoryPairLimitExceeded):
        check_memory_pair(a, b, _request(), r, limits=MemoryPairLimits(max_total_nodes=1))


@pytest.mark.parametrize("mutate", [
    lambda r: r.update(n=7.0), lambda r: r.update(source_k=True),
    lambda r: r.update(stream_sha256="0"*64), lambda r: r.update(trace_sha256="0"*64),
    lambda r: r.update(stream_format="other"), lambda r: r["outcomes"]["success"].update(success=99),
    lambda r: r["sectors"]["target"]["z"].update(peak_nodes=999),
    lambda r: r["sectors"]["source"]["x"].update(nodes=False),
    lambda r: r.update(first_discordance=None),
])
def test_altered_claims_fail_after_rehashing(mutate):
    a, b = _subjects()
    r = run_memory_pair(a, b, _request())
    assert r["first_discordance"] is not None
    mutate(r)
    with pytest.raises(InvalidMemoryPairReceipt, match="replay"):
        check_memory_pair(a, b, _request(), _resign(r))


def test_reader_does_not_call_producer_frames_or_hybrid(monkeypatch):
    a, b = _subjects()
    request = _request(osd_bits=0, source={"max_weight": 3, "max_nodes": 0})
    receipt = run_memory_pair(a, b, request)
    assert receipt["sectors"]["source"]["z"]["fallback_limit"] > 0
    assert receipt["sectors"]["target"]["x"]["budget_exhausted"] == 0
    assert sum(receipt["outcomes"]["decoder_failure"].values()) > 0

    def forbid(*args, **kwargs):
        pytest.fail("replay called a producer")

    monkeypatch.setattr(api, "observe", forbid)
    monkeypatch.setattr(CSSLogicalFrame, "from_packed", forbid)
    monkeypatch.setattr(CSSBPBranchDecoder, "decode", forbid)
    assert check_memory_pair(a, b, request, receipt)["status"] == "verified"


def test_replay_detects_trace_difference_even_if_outcomes_match(monkeypatch):
    a, b = _subjects()
    receipt = run_memory_pair(a, b, _request(iterations=2))
    replay = api.replay_trials

    def changed(*args):
        for row, src, dst in replay(*args):
            if row["trial_index"] == 23:
                src["x"]["bp_error"] = "0x80"
            yield row, src, dst

    monkeypatch.setattr(api, "replay_trials", changed)
    with pytest.raises(InvalidMemoryPairReceipt, match="replay"):
        check_memory_pair(a, b, _request(iterations=2), receipt)


@pytest.mark.parametrize("probability", [0, 1_000_000])
def test_endpoint_priors_and_empty_block(probability):
    for code in (steane(), CSSCode(BinaryMatrix.zeros(0, 0), BinaryMatrix.zeros(0, 0))):
        request = _request(probability_ppm=probability, target={"max_weight": code.n, "max_nodes": 0})
        receipt = run_memory_pair(code, code, request)
        checked = check_memory_pair(code, code, request, receipt)
        assert checked["statistics"]["difference_target_minus_source"] == 0
        assert checked["first_discordance"] is None
