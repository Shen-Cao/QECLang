from fractions import Fraction
from importlib import import_module
import json
from pathlib import Path

import pytest

from qeclang.constructions import hypergraph_product, repetition_check
from qeclang.constructions.simplex import simplex_check
from qeclang.constructions.simplex_product import simplex_repetition


@pytest.fixture
def reference(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "scripts"))
    return import_module("simplex_gap.oracle")


@pytest.mark.parametrize("m", [2, 3, 4])
@pytest.mark.parametrize("length", [2, 3])
def test_full_parameter_grid(reference, m, length):
    row = reference.oracle(m, length)
    assert json.loads(json.dumps(row)) == row
    assert 0 < row["words"] <= 1_000_000
    packed = hypergraph_product(simplex_check(m), repetition_check(length))
    assert simplex_repetition(m, length).to_packed() == packed
    n = (1 << m)-1
    assert (row["n"], row["k"]) == (packed.n, m)
    assert (row["rank_x"], row["rank_z"]) == ((n-m)*length, n*(length-1))
    assert (row["d_x"], row["d_z"]) == (length, (n+1)//2)
    assert row["seed"] == dict(n=n, rank=n-m, distance=(n+1)//2, minimum_weight=n//2, multiplicity=n)
    assert (row["minimum_weight"], row["multiplicity"], row["logical_classes"]) == (n//2, n, n)
    assert row["parity_available"] is False
    assert row["violated_projections"] == 1 << (n-m-1)
    assert (row["projected_weight"], row["line_count"], row["capacity"]) == (3, n*(n-1)//6, n//2)
    assert Fraction(*row["price_ratio"]) == Fraction(n, 3)
    assert row["obstruction_even_with_parity"] == (m == 4)
    assert row["row_method"] == ("full_span" if m < 4 else "projected_span")
    assert row["x_method"] == ("kernel" if m < 4 else "weight_layers")
    assert row["z_method"] == ("projected_lifts" if (m, length) == (4, 3) else "kernel")


@pytest.mark.parametrize(("m", "length"), [(3, 3), (4, 2)])
def test_all_lower_bound_lifts_match_entire_kernel(reference, m, length):
    full = reference.oracle(m, length)
    small = reference.oracle(m, length, max_words=100_000)
    assert small["z_method"] == "projected_lifts" and small["words"] < full["words"]
    assert small == dict(full, z_method="projected_lifts", words=small["words"])
    assert reference.oracle(m, length, max_words=small["words"]) == small
    with pytest.raises(ValueError, match="max_words"):
        reference.oracle(m, length, max_words=small["words"]-1)


def _span(rows):
    words = {0}
    for row in rows:
        words |= {word ^ row for word in words}
    return words


@pytest.mark.parametrize("length", [2, 3])
def test_direct_physical_census(reference, length):
    code = simplex_repetition(2, length).to_packed()
    row = reference.oracle(2, length)
    physical = range(1 << code.n)
    for opposite, same, key in ((code.hx, code.hz, "d_z"), (code.hz, code.hx, "d_x")):
        logical = {w for w in physical if opposite.matvec(w) == 0} - _span(same.rows)
        assert min(w.bit_count() for w in logical) == row[key]
    corrections = [w for w in physical if code.hx.matvec(w) == 1]
    minimum = min(w.bit_count() for w in corrections)
    best = [w for w in corrections if w.bit_count() == minimum]
    stabilizers = _span(code.hz.rows)
    classes = {min(w ^ s for s in stabilizers) for w in best}
    assert (minimum, len(best), len(classes)) == (
        row["minimum_weight"], row["multiplicity"], row["logical_classes"])


def test_limits_precede_matrix_allocation(reference, monkeypatch):
    def forbidden(*args):
        raise AssertionError("unadmitted seed")

    monkeypatch.setattr(reference, "simplex_check", forbidden)
    for m, length in ((1, 2), (2, 1), (2.0, 2), (2, 3.0), (2**100, 2), (2, 2**100)):
        with pytest.raises(ValueError):
            reference.oracle(m, length)
    for cap in (True, -1, 0, 15, 16.0, 2**63):
        with pytest.raises(ValueError, match="max_words"):
            reference.oracle(4, 3, max_words=cap)
