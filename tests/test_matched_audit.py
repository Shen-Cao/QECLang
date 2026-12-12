"""Transcript verification against physical checks and independent noise controls."""
from copy import deepcopy
from hashlib import sha256
from itertools import product
import json

import pytest

from qeclang.algebra import BinaryMatrix as M
from qeclang.analysis.frames import CSSLogicalFrame
from qeclang.codes import CSSCode
from qeclang.decoding import matched, matched_audit
from qeclang.decoding.matched_audit import audit_matched_trials


SOURCE = CSSCode(M((3, 3, 0), 3), M((3,), 3))
TARGET = CSSCode(M((1, 2), 3), M((), 3))
ZERO = {"x": "0x0", "z": "0x0"}


def _arm(code, outcome):
    if outcome == "decoder_failure":
        correction = None
    elif outcome == "success":
        correction = {"x": "0x3", "z": "0x3" if code is SOURCE else "0x0"}
    else:
        correction = {"x": "0x4", "z": "0x0"}
    return {"outcome": outcome, "syndrome": {"sx": "0x0", "sz": "0x0"},
            "validated_correction": correction, "residual": deepcopy(correction)}


def _trial(i=0, left="success", right="logical_failure"):
    return {"trial_index": i, "error": ZERO.copy(),
            "source": _arm(SOURCE, left), "target": _arm(TARGET, right)}


def _read(rows, **overrides):
    settings = {"probability": 0, "trials": 1, "seed": 42, **overrides}
    return audit_matched_trials(SOURCE, TARGET, rows, **settings)


def test_all_outcome_pairs_and_first_block_discordance():
    labels = ("decoder_failure", "logical_failure", "success")
    rows = [_trial(i, a, b) for i, (a, b) in enumerate(product(labels, repeat=2))]
    checked = _read(rows, trials=9)
    assert checked["outcomes"] == {a: dict.fromkeys(labels, 1) for a in labels}
    assert checked["arm_outcomes"] == {arm: dict.fromkeys(labels, 3) for arm in ("source", "target")}
    assert checked["first_discordance"] == rows[2]
    assert not checked["decoder_provenance_verified"]
    assert _read([rows[0]])["first_discordance"] is None
    rows[2]["target"]["validated_correction"].clear()
    assert checked["first_discordance"]["target"]["validated_correction"]["x"] == "0x3"


def test_native_trial_stream_replays_without_frames_or_decoder_calls(monkeypatch):
    source = CSSCode(M((3, 12, 15), 5), M((15, 0), 5))
    target = CSSCode(M((1, 2, 4, 8), 5), M((0,), 5))
    settings = dict(probability=0.37, trials=97, seed=-7221)
    rows = []
    experiment = matched.simulate_matched_css_memory(source, target, **settings, observe=rows.append)
    assert experiment["source_k"] != experiment["target_k"] and experiment["first_discordance"]

    def forbid(*args, **kwargs):
        pytest.fail("transcript audit invoked the simulation or logical-frame implementation")

    for name in ("_recover", "_sample_depolarizing_error", "_classify_css_residual", "_validated_frame"):
        monkeypatch.setattr(matched, name, forbid)
    for name in ("contains", "rank", "matvec", "row_basis"):
        monkeypatch.setattr(M, name, forbid)
    monkeypatch.setattr(CSSLogicalFrame, "from_packed", forbid)

    def disposable():
        for row in rows:
            yield row
            row.clear()

    review = audit_matched_trials(source, target, disposable(), **settings)
    assert review["status"] == "checked" and all(not row for row in rows)
    for key in ("source", "target", "n", "source_k", "target_k", "physical_error_probability",
                "trials", "seed", "stream_format", "stream_sha256", "outcomes",
                "arm_outcomes", "first_discordance"):
        assert review[key] == experiment[key]
    assert json.loads(json.dumps(review, allow_nan=False)) == review


def test_independent_multibyte_stream_and_zero_width():
    encoded = bytes.fromhex("b600 dd01 6e00 0600 2400 1300")
    free = CSSCode(M((), 9), M((), 9))
    rows = []
    for i in range(3):
        x, z = (int.from_bytes(encoded[j:j+2], "little") for j in (4*i, 4*i+2))
        error = {"x": hex(x), "z": hex(z)}
        arm = dict(outcome="logical_failure", syndrome=dict(sx="0x0", sz="0x0"),
                   validated_correction=ZERO, residual=error)
        rows.append(dict(trial_index=i, error=error, source=arm, target=arm))
    audit = audit_matched_trials(free, free, rows, probability=.67, trials=3, seed=109)
    assert audit["stream_sha256"] == sha256(b"qeclang.paired_pauli_stream.v1\n9 3\n" + encoded).hexdigest()
    empty = CSSCode(M((), 0), M((), 0))
    arm = dict(outcome="success", syndrome=dict(sx="0x0", sz="0x0"),
               validated_correction=ZERO, residual=ZERO)
    rows = [dict(trial_index=0, error=ZERO, source=arm, target=arm)]
    audit = audit_matched_trials(empty, empty, rows, probability=1, trials=1, seed=109)
    assert audit["stream_sha256"] == sha256(b"qeclang.paired_pauli_stream.v1\n0 1\n").hexdigest()


@pytest.mark.parametrize("alter", [
    lambda r: r.update(trial_index=False), lambda r: r.update(trial_index=1),
    lambda r: r.update(extra=True), lambda r: r.pop("target"),
    lambda r: r["error"].update(z="0x1"), lambda r: r["error"].update(x="0x00"),
    lambda r: r["error"].update(y="0x0"), lambda r: r["error"].update(x="0x" + "f" * 10000),
    lambda r: r["source"].update(outcome="decoder_failure"),
    lambda r: r["source"].update(validated_correction=None),
    lambda r: r["source"]["syndrome"].update(sx="0x1"),
    lambda r: r["target"]["syndrome"].update(sz="0x1"),
    lambda r: r["target"]["validated_correction"].update(x="0x8"),
    lambda r: r["source"]["validated_correction"].update(x="0x1"),
    lambda r: r["target"]["residual"].update(x="0x0"),
    lambda r: r["target"].update(outcome="success"), lambda r: r["source"].update(residual=None),
    lambda r: r["source"]["residual"].update(x=True),
    lambda r: r["target"].update(outcome="decoder_failure", validated_correction=None),
    lambda r: r["target"].update(outcome="success", validated_correction=None, residual=None),
])
def test_invalid_transcript_rows_raise_without_a_partial_summary(alter):
    row = _trial()
    alter(row)
    with pytest.raises(ValueError):
        _read([row])


def test_exact_length_and_seeded_sequence():
    with pytest.raises(ValueError, match="ended"):
        _read([_trial()], trials=2)
    with pytest.raises(ValueError, match="seeded"):
        _read([_trial()], probability=1)

    def extra():
        yield _trial()
        yield _trial(1)
        pytest.fail("reader advanced beyond the first superfluous row")

    with pytest.raises(ValueError, match="extra"):
        _read(extra())


@pytest.mark.parametrize("name", ["max_qubits", "max_checks", "max_edges", "max_frame_bits",
                                  "max_validation_work", "max_trials", "max_site_draws"])
def test_resource_caps_apply_before_advancing_the_iterator(monkeypatch, name):
    def forbidden(*args):
        pytest.fail("audit sampled or consumed a row before input admission")

    monkeypatch.setattr(matched_audit, "Random", forbidden)
    limits = matched.MatchedDecodingLimits(**{name: 0})
    with pytest.raises(matched.MatchedDecodingLimitExceeded, match=name):
        _read(iter(forbidden, None), limits=limits)
