from itertools import product
import json
from pathlib import Path
from random import Random

import pytest

from qeclang.analysis.simplex_gap import classify_simplex_z, simplex_z_word
from qeclang.constructions import simplex_repetition
from qeclang.decoding.simplex import decode_simplex_product, decode_simplex_seed
from qeclang.decoding.simplex import product as decoder
from qeclang.decoding.walsh import WalshLimitExceeded, walsh_work


def _edge_cost(b, rows, projection, anchor):
    edges = []
    for i, levels in rows.items():
        parity = 0
        for j in range(b):
            parity ^= int(j in levels) ^ int(j == anchor and i in projection)
            if parity:
                edges.append((i, j))
        assert parity == 0
    return edges


def test_anchor_matches_every_possible_concentrated_correction_cost():
    for b in range(2, 6):
        for labels in product(range(1 << b), repeat=2):
            rows = {i: [j for j in range(b) if mask >> j & 1] for i, mask in enumerate(labels)}
            projection = [i for i in rows if len(rows[i]) % 2]
            oracle = [_edge_cost(b, rows, projection, j) for j in range(b)]
            anchor, cost = decoder._anchor(rows, len(projection), b)
            assert cost == min(map(len, oracle)) and anchor == list(map(len, oracle)).index(cost)
            actual = decoder._concentrate([], rows, anchor, 3, b)
            assert actual == [3*b+i*(b-1)+j for i, j in oracle[anchor]]


def test_every_slice_matches_the_same_seed_and_multiplicity():
    m, b = 4, 6
    for syndrome in ([], [0, 7], [0, 1, 2, 4, 7, 9], list(range(11))):
        seed = decode_simplex_seed(m, syndrome)
        for j in range(b):
            result = decode_simplex_product(m, [b*i+j for i in syndrome], b)
            assert result["minimum_weight"] == seed["minimum_weight"]
            assert result["multiplicity"] == result["logical_classes"] == seed["multiplicity"]
            assert result["projected_labels"] == seed["minimizing_labels"]
            assert result["correction"] == [b*i+j for i in seed["correction"]]
            assert result["transforms"] == 1


def test_arbitrary_syndromes_check_against_explicit_physical_rows():
    rng = Random(8107)
    for m, b in ((3, 7), (4, 3), (5, 12)):
        code = simplex_repetition(m, b)
        for density in (.02, .1, .4, 1.):
            labels = [i for i in range(code.hx.nrows) if rng.random() < density]
            result = decode_simplex_product(m, labels, b)
            bits = bytearray(code.n)
            for j in result["correction"]:
                bits[j] = 1
            assert [i for i, x in enumerate(code.hx.matvec_bits(bits)) if x] == labels
            assert result["upper_bound"] == sum(bits) == min(result["independent_weight"],
                                                             result["concentrated_weight"])
            assert result["projected_minimum"] <= result["lower_bound"] <= result["upper_bound"]
            if result["status"] == "bounded":
                assert result["minimum_weight"] is result["multiplicity"] is result["logical_classes"] is None


def test_materialization_free_family_gap_and_coordinate_origins(monkeypatch):
    m = 9
    def forbidden(*args, **kwargs):
        pytest.fail("constructed full check matrix")

    monkeypatch.setattr("qeclang.constructions.simplex_product.SparseBinaryMatrix.from_supports", forbidden)
    sample = simplex_z_word(m)
    result = decode_simplex_product(m, sample["sx"])
    assert result["n"] == 258826
    assert result["status"] == "exact" and result["minimum_weight"] == 255
    assert result["multiplicity"] == result["logical_classes"] == 511
    assert result["label"] == 0
    assert classify_simplex_z(m, result["correction"])["label"] == 511


def test_transform_allowance_accumulates_before_solving(monkeypatch):
    per_call = walsh_work(7, 3)
    exact = decode_simplex_product(3, [0, 1, 7], 3, max_work=3*per_call)
    assert exact["transforms"] == 3 and exact["walsh_work"] == 3*per_call
    monkeypatch.setattr(decoder, "decode_simplex_seed", lambda *a, **k: pytest.fail("unadmitted solve"))
    with pytest.raises(WalshLimitExceeded, match="max_work"):
        decode_simplex_product(3, [0, 1, 7], 3, max_work=3*per_call-1)
    with pytest.raises(WalshLimitExceeded, match="max_states"):
        decode_simplex_product(3, [0], max_states=7)
    for data in ([-1], [0, 0], [1, 0], [True], [16], None):
        with pytest.raises(ValueError):
            decode_simplex_product(3, data)
    with pytest.raises(ValueError, match="max_sites"):
        decode_simplex_product(10**20, [])


def test_a_tight_weight_bound_need_not_count_all_minima():
    result = decode_simplex_product(3, [0, 1], 2)
    assert result["status"] == "exact" and result["minimum_weight"] == 1
    assert result["method"] == "concentrated" and result["projected_minimum"] == 0
    assert result["multiplicity"] is result["logical_classes"] is None


def test_smoke_checks_against_materialized_supports(capsys, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/"scripts"))
    from simplex_gap import decode_benchmark
    assert decode_benchmark.main(["--smoke"]) == 0
    header, left, right, physical, summary = map(json.loads, capsys.readouterr().out.splitlines())
    assert header["smoke"] and summary["valid_campaign"] and summary["verified_words"] == 3
    assert left["result"]["exact"] == 4 and right["result"]["bounded"] == 1
    assert physical["observations"][0]["multiplicity"] == 15
    original = decoder.decode_simplex_product
    monkeypatch.setattr(decode_benchmark, "decode_simplex_product",
                        lambda *args: {**original(*args), "correction": []})
    assert decode_benchmark.main(["--smoke"]) == 2
    assert not json.loads(capsys.readouterr().out.splitlines()[-1])["valid_campaign"]
