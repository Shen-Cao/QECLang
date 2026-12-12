from importlib import import_module
import json
from pathlib import Path

import pytest


@pytest.fixture
def reference(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "scripts"))
    return import_module("simplex_gap.projection_oracle")


@pytest.mark.parametrize("m,length,n,single,histogram,minimizers,classes", [
    (2, 2, 7, 3, [1, 3], 8, 8),
    (2, 3, 11, 4, [1, 5, 2], 28, 19),
    (2, 4, 15, 5, [1, 7, 8], 64, 41),
    (3, 2, 18, 31, [1, 18, 107, 122, 8], 645, 504),
])
def test_all_physical_syndromes(reference, m, length, n, single, histogram, minimizers, classes):
    cost = (1 << n) + (1 << ((1 << m)-1))
    row = reference.oracle(m, length, max_words=cost)
    assert json.loads(json.dumps(row)) == row
    assert (row["m"], row["length"], row["n"], row["words"]) == (m, length, n, cost)
    assert row["minimum_histogram"] == {str(i): count for i, count in enumerate(histogram)}
    assert row["total_minimizers"] == minimizers
    assert row["total_minimizing_classes"] == classes
    assert row["syndromes"] == row["exact"] + row["bounded"] == sum(histogram)
    assert single == row["single_slice"] <= row["counted"] <= row["exact"]
    assert single <= row["projected_tight"] <= row["syndromes"]
    assert row["trellis_exact"] == row["trellis_class_counts_checked"] == row["syndromes"]
    assert row["newly_resolved"] == row["bounded"]
    assert row["newly_counted"] == row["syndromes"] - row["counted"]
    assert len(row["unresolved_examples"]) == min(5, row["bounded"])
    for case in row["unresolved_examples"]:
        assert len({i % length for i in case["syndrome"]}) > 1
        assert case["lower_bound"] <= case["minimum_weight"] <= case["upper_bound"]
        assert case["lower_bound"] < case["upper_bound"]
        assert case["multiplicity"] >= case["logical_classes"] >= 1


def test_limits_before_enumeration(reference, monkeypatch):
    def denied(*args):
        raise AssertionError("unexpected enumeration")

    monkeypatch.setattr(reference, "_minima", denied)
    for m, length in ((True, 2), (2, 2.0), (2, 1), (2, 5), (3, 3), (2**100, 2)):
        with pytest.raises(ValueError):
            reference.oracle(m, length)
    for limit in (0, True, -1, 1.0, 2**63, (1 << 18) + 127):
        with pytest.raises(ValueError, match="max_words"):
            reference.oracle(3, 2, max_words=limit)


@pytest.mark.parametrize("change,error", [
    ({"correction": [0]}, "syndrome"),
    ({"correction": [False]}, "support"),
    ({"label": 1}, "label"),
    ({"projected_labels": [False]}, "projected_labels"),
    ({"projected_minimum": 1}, "projected_minimum"),
    ({"projected_multiplicity": 0}, "projected_multiplicity"),
    ({"upper_bound": 1}, "upper_bound"),
    ({"lower_bound": 1}, "bounds"),
    ({"minimum_weight": None}, "minimum_weight"),
    ({"status": "bounded"}, "status"),
    ({"multiplicity": None}, "multiplicity"),
    ({"logical_classes": 2}, "logical_classes"),
])
def test_wrong_answers_at_zero(reference, monkeypatch, change, error):
    decode = reference.decode_simplex_product

    def tamper(*args):
        return decode(*args) | change

    monkeypatch.setattr(reference, "decode_simplex_product", tamper)
    with pytest.raises(ArithmeticError, match=error):
        reference.oracle(2, 2)


def test_unsorted_projected_ties(reference, monkeypatch):
    decode = reference.decode_simplex_product

    def reverse(*args):
        result = decode(*args)
        return result | {"projected_labels": result["projected_labels"][::-1]}

    monkeypatch.setattr(reference, "decode_simplex_product", reverse)
    with pytest.raises(ArithmeticError, match="projected_labels"):
        reference.oracle(2, 2)


def test_valid_nonminimal_word_cannot_certify_weight(reference, monkeypatch):
    decode = reference.decode_simplex_product

    def forged(m, syndrome, length):
        result = decode(m, syndrome, length)
        if syndrome == [0, 2]:
            # VV sites 0,1 and CC edge 1 give the right syndrome, but VV sites 0,2 suffice.
            result.update(correction=[0, 1, 10], label=0, status="exact",
                          lower_bound=3, upper_bound=3, minimum_weight=3)
        return result

    monkeypatch.setattr(reference, "decode_simplex_product", forged)
    with pytest.raises(ArithmeticError, match="bounds"):
        reference.oracle(2, 3)


def test_unresolved_example_reports_enumerated_truth(reference, monkeypatch):
    decode = reference.decode_simplex_product

    def partial(m, syndrome, length):
        result = decode(m, syndrome, length)
        if syndrome == [0, 2]:
            result.update(correction=[0, 1, 10], label=0, status="bounded", lower_bound=1,
                          upper_bound=3, minimum_weight=None, multiplicity=None, logical_classes=None)
        return result

    monkeypatch.setattr(reference, "decode_simplex_product", partial)
    row = reference.oracle(2, 3)
    assert {"syndrome": [0, 2], "lower_bound": 1, "upper_bound": 3, "minimum_weight": 2,
            "multiplicity": 10, "logical_classes": 4} in row["unresolved_examples"]
    assert row["newly_resolved"] >= 1


@pytest.mark.parametrize("change,error", [
    ({"status": "bounded"}, "status"),
    ({"minimum_weight": 1}, "minimum_weight"),
    ({"lower_bound": 1}, "lower_bound"),
    ({"upper_bound": 3}, "upper_bound"),
    ({"multiplicity": 4}, "multiplicity"),
    ({"logical_classes": 10}, "logical_classes"),
    ({"optimal_labels": [0, 1, 2]}, "optimal_labels"),
    ({"optimal_labels": [0, 1, 2, 3, 3]}, "optimal_labels"),
    ({"optimal_labels": [0, 2, 1, 3]}, "optimal_labels"),
    ({"optimal_labels": [False, 1, 2, 3]}, "optimal_labels"),
    ({"correction": [0, 1]}, "syndrome"),
    ({"correction": [0, 2], "label": 1}, "label"),
    ({"correction": [0, 1, 10], "label": 0}, "minimum physical word"),
])
def test_trellis_wrong_answers_in_degenerate_fiber(reference, monkeypatch, change, error):
    decode = reference.decode_simplex_trellis

    def tamper(m, syndrome, length):
        result = decode(m, syndrome, length)
        # This syndrome has ten minimizing physical words in four logical classes.
        if syndrome == [0, 2]:
            return result | change
        return result

    monkeypatch.setattr(reference, "decode_simplex_trellis", tamper)
    with pytest.raises(ArithmeticError, match=error):
        reference.oracle(2, 3)
