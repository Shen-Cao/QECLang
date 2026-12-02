from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from itertools import product
import json
from random import Random
from types import SimpleNamespace

import pytest

from qeclang.algebra import BinaryMatrix as M
from qeclang.analysis.certificate_io import presentation_fingerprint
from qeclang.codes import CSSCode
from qeclang.decoding import css_decode
from qeclang.decoding import paired
from qeclang.transforms import permute_qubits


def _pair():
    source = CSSCode(M((3, 12), 5), M((15,), 5))
    permutation = [2, 4, 0, 1, 3]
    moved = permute_qubits(source, permutation)
    a, b = moved.hx.rows
    c, = moved.hz.rows
    target = CSSCode(M((a ^ b, b, a ^ b), 5), M((c, c, 0), 5))
    relation = {"schema": "qeclang.css_metric_relation.v1",
                "source": presentation_fingerprint(source), "target": presentation_fingerprint(target),
                "permutation": permutation,
                "maps": {"x_forward": [[0, 1], [1], [0, 1]], "x_reverse": [[0, 1], [1]],
                         "z_forward": [[0], [0], []], "z_reverse": [[1]]}}
    return source, target, relation


class _Decoder:
    name = "fixture"

    def __init__(self, code, decode):
        self.code = code
        self.decode = decode
        self.configuration = {"fixture": True}


def _correction(x, z, success=True):
    return SimpleNamespace(success=success, x=SimpleNamespace(error=x), z=SimpleNamespace(error=z))


def _fixed(code, x, z, success=True):
    return _Decoder(code, lambda sx, sz: _correction(x, z, success))


def test_independent_paired_outcome_and_stream_oracle():
    """Count physical stabilizer residuals directly on each arm's own checks."""
    source, target, relation = _pair()
    n, trials, seed, p = source.n, 63, -7221, 0.42
    observed = [[], []]

    def recording_decoder(i, code):
        def decode(sx, sz):
            observed[i].append((sx, sz))
            return css_decode(code, sx, sz)
        return _Decoder(code, decode)

    result = paired.simulate_paired_css_memory(
        source, target, relation, p, trials=trials, seed=seed,
        source_decoder=recording_decoder(0, source), target_decoder=recording_decoder(1, target))
    rng = Random(seed)
    encoded = bytearray(f"qeclang.paired_pauli_stream.v1\n{n} {trials}\n".encode())
    joint = dict.fromkeys(("n00", "n01", "n10", "n11"), 0)
    first_difference = None
    for trial in range(trials):
        labels = [rng.randrange(1, 4) if rng.random() < p else 0 for _ in range(n)]
        components = [sum(((label >> bit) & 1) << i for i, label in enumerate(labels))
                      for bit in (0, 1)]
        encoded.extend(components)
        moved = [sum(((word >> i) & 1) << j for i, j in enumerate(relation["permutation"]))
                 for word in components]
        failed = []
        for index, (code, (x, z)) in enumerate(((source, components), (target, moved))):
            syndrome = code.hx.matvec(z), code.hz.matvec(x)
            assert observed[index][trial] == syndrome
            correction = css_decode(code, *syndrome)
            trivial = (code.hx.contains(x ^ correction.x.error)
                       and code.hz.contains(z ^ correction.z.error))
            failed.append(int(not trivial))
        joint[f"n{failed[0]}{failed[1]}"] += 1
        if failed[0] != failed[1] and first_difference is None:
            first_difference = trial
            sample = result["first_discordance"]
            assert sample["trial_index"] == trial
            assert sample["source_error"] == dict(x=hex(components[0]), z=hex(components[1]))
            for arm, i, code in (("source", 0, source), ("target", 1, target)):
                item = sample[arm]
                sx, sz = observed[i][trial]
                assert item["syndrome"] == dict(sx=hex(sx), sz=hex(sz))
                corr = css_decode(code, sx, sz)
                assert item["validated_correction"] == dict(x=hex(corr.x.error), z=hex(corr.z.error))
                residual = item["source_frame_residual"]
                trivial = (source.hx.contains(int(residual["x"], 16))
                           and source.hz.contains(int(residual["z"], 16)))
                assert int(not trivial) == failed[i]
    assert list(map(len, observed)) == [trials, trials]
    assert result["stream_sha256"] == sha256(encoded).hexdigest()
    canonical = json.dumps(relation, sort_keys=True, separators=(",", ":")).encode()
    assert result["relation_sha256"] == sha256(canonical).hexdigest()
    assert result["statistics"]["joint_counts"] == joint
    assert first_difference is not None
    assert joint["n01"] + joint["n10"] > 0
    assert result["syndrome_pairs_verified"] == trials


@pytest.mark.parametrize("source_words,target_words,expected", [
    ((0, 0), (20, 0), ("success", "success")),  # relabeled X stabilizer
    ((0, 0), (8, 0), ("success", "logical_failure")),  # old free site 4 to site 3
    ((16, 0), (0, 0), ("logical_failure", "success")),
    ((0, 0), (0, 1), ("success", "decoder_failure")),  # wrong syndrome on target
    ((32, 0), (8, 0), ("decoder_failure", "logical_failure")),  # malformed source correction
    ((None, None, False), (None, None, False), ("decoder_failure", "decoder_failure")),
])
def test_exact_control_outcomes(source_words, target_words, expected):
    source, target, relation = _pair()
    result = paired.simulate_paired_css_memory(
        source, target, relation, 0, trials=4, seed=2,
        source_decoder=_fixed(source, *source_words), target_decoder=_fixed(target, *target_words))
    assert result["outcomes"][expected[0]][expected[1]] == 4
    sample = result["first_discordance"]
    if (expected[0] == "success") != (expected[1] == "success"):
        assert sample["trial_index"] == 0
        assert sample["source_error"] == dict(x="0x0", z="0x0")
        for i, (arm, words) in enumerate((("source", source_words), ("target", target_words))):
            item = sample[arm]
            assert item["syndrome"] == dict(sx="0x0", sz="0x0")
            assert item["outcome"] == expected[i]
            assert item["validated_correction"] == (
                None if expected[i] == "decoder_failure" else dict(x=hex(words[0]), z=hex(words[1])))
        if target_words == (8, 0):
            assert sample["target"]["source_frame_residual"] == dict(x="0x10", z="0x0")
    else:
        assert sample is None
    for arm, status in zip(("source", "target"), expected):
        assert result["arm_outcomes"][arm][status] == 4
        assert result["statistics"][arm]["failures"] == 4 * (status != "success")


def test_actual_syndromes_verified_before_decoding(monkeypatch):
    source, target, relation = _pair()
    monkeypatch.setattr(paired, "_sample_depolarizing_error", lambda *args: (0, 1))
    # Model a fault in the per-shot coordinate transport after the relation was checked.
    monkeypatch.setattr(paired, "_relabel_word", lambda word, permutation: word)
    def fail(*args):
        pytest.fail("syndrome mismatch reached decoder")

    with pytest.raises(ArithmeticError, match="syndromes"):
        paired.simulate_paired_css_memory(source, target, relation, 1, trials=1, seed=2,
                                          source_decoder=_Decoder(source, fail))


def test_rejects_bad_relation_before_sampling(monkeypatch):
    source, target, relation = _pair()
    monkeypatch.setattr(paired, "Random", lambda seed: pytest.fail("RNG touched"))
    bad = [dict(relation, schema="other"), dict(relation, surplus=True),
           dict(relation, source=relation["target"]), dict(relation, target=relation["source"]),
           dict(relation, permutation=[True, 2, 3, 4, 0]), dict(relation, permutation=[1] * 5),
           dict(relation, permutation=[0, 1, 2, 3, 4])]
    for key, value in (("x_forward", [1]), ("x_reverse", [1]), ("z_reverse", [2]),
                       ("z_forward", []), ("z_forward", [True]), ("x_forward", [1, 0])):
        record = deepcopy(relation)
        record["maps"][key][0] = value
        bad.append(record)
    for record in bad:
        with pytest.raises(ValueError):
            paired.simulate_paired_css_memory(source, target, record, 0, trials=1, seed=0)


def test_native_policy_and_seed_replay():
    args = _pair()
    options = dict(trials=15, seed=71, iterations=0, limits=paired.PairedDecodingLimits(max_osd_bits=0))
    report = paired.simulate_paired_css_memory(*args, 0.4, **options)
    assert report == paired.simulate_paired_css_memory(*args, 0.4, **options)
    assert report["schema"] == "qeclang.paired_css_memory.v1"
    assert len(report["provenance"]["source_sha256"]) == 64
    assert report["arm_outcomes"]["source"]["decoder_failure"] > 0
    for arm, sector in product(("source", "target"), ("x", "z")):
        policy = report["decoders"][arm]["configuration"][sector]
        assert policy["fallback"] == "osd0" and policy["schedule"] == "parallel"
        assert policy["probabilities"] == pytest.approx([2 * 0.4 / 3] * 5)
    assert json.loads(json.dumps(report, allow_nan=False)) == report


def test_resource_refusals_before_sampling(monkeypatch):
    args = _pair()
    monkeypatch.setattr(paired, "Random", lambda seed: pytest.fail("RNG touched"))
    names = ("max_qubits", "max_checks", "max_edges", "max_map_indices", "max_relation_work",
             "max_relation_bits", "max_frame_bits", "max_validation_work", "max_trials",
             "max_iterations", "max_site_draws")
    for key in names:
        limits = replace(paired.PairedDecodingLimits(), **{key: 0})
        with pytest.raises(paired.PairedDecodingLimitExceeded, match=key):
            paired.simulate_paired_css_memory(*args, 0.1, trials=1, seed=0, limits=limits)
    with pytest.raises(ValueError):
        paired.PairedDecodingLimits(max_trials=True)


def test_rejects_invalid_controls_before_sampling(monkeypatch):
    source, target, relation = _pair()
    monkeypatch.setattr(paired, "Random", lambda seed: pytest.fail("RNG touched"))
    for key, value in (("trials", True), ("trials", 0), ("seed", False), ("probability", True),
                       ("probability", float("nan")), ("iterations", -1), ("confidence", 1),
                       ("target_decoder", _fixed(source, 0, 0))):
        options = dict(probability=0.2, trials=1, seed=1)
        options[key] = value
        with pytest.raises(ValueError):
            paired.simulate_paired_css_memory(source, target, relation, **options)


def test_decoder_exception_aborts_without_partial_result():
    source, target, relation = _pair()

    def abort(sx, sz):
        raise RuntimeError("decoder backend unavailable")

    with pytest.raises(RuntimeError, match="unavailable"):
        paired.simulate_paired_css_memory(source, target, relation, 0, trials=3, seed=0,
                                          target_decoder=_Decoder(target, abort))


def test_stream_digest_pads_every_word_and_uses_little_endian():
    code = CSSCode(M.zeros(0, 9), M.zeros(0, 9))
    relation = dict(schema="qeclang.css_metric_relation.v1", permutation=list(range(9)),
                    source=presentation_fingerprint(code), target=presentation_fingerprint(code),
                    maps=dict(x_forward=[], x_reverse=[], z_forward=[], z_reverse=[]))
    result = paired.simulate_paired_css_memory(code, code, relation, .67, trials=3, seed=109)
    words = bytes.fromhex("b600 dd01 6e00 0600 2400 1300")
    assert result["stream_sha256"] == sha256(b"qeclang.paired_pauli_stream.v1\n9 3\n" + words).hexdigest()


def test_empty_block_and_full_rank_state():
    for n in (0, 2):
        code = CSSCode(M.identity(n), M.zeros(0, n))
        x_map = [[i] for i in range(n)]
        relation = dict(schema="qeclang.css_metric_relation.v1", permutation=list(range(n)),
                        source=presentation_fingerprint(code), target=presentation_fingerprint(code),
                        maps=dict(x_forward=x_map, x_reverse=x_map, z_forward=[], z_reverse=[]))
        report = paired.simulate_paired_css_memory(code, code, relation, 1, trials=3, seed=0)
        assert (report["n"], report["k"]) == (n, 0)
        assert report["outcomes"]["success"]["success"] == 3
