from importlib import import_module
from pathlib import Path

import pytest

from qeclang.constructions.simplex_product import simplex_repetition


@pytest.fixture
def reference(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "scripts"))
    return import_module("simplex_gap.posterior_table")


@pytest.mark.parametrize(("m", "length", "a", "d"), [
    (2, 2, 0, 1), (2, 3, 1, 1), (2, 4, 1, 2), (2, 4, 3, 5), (3, 2, 2, 5),
])
def test_joint_table_and_recovery_against_physical_words(reference, m, length, a, d):
    code = simplex_repetition(m, length).to_packed()
    classes = range(1 << m)
    rows = [dict(masses=[0]*len(classes), class_minima=[code.n+1]*len(classes))
            for _ in range(1 << code.hx.nrows)]
    for word in range(1 << code.n):
        row = rows[code.hx.matvec(word)]
        label = 0
        for j, block in enumerate((0, 1, 3)[:m]):
            for k in range(length):
                if word & (1 << (block*length+k)):
                    label ^= 1 << j
        w = word.bit_count()
        row["masses"][label] += a**w * (d-a)**(code.n-w)
        row["class_minima"][label] = min(row["class_minima"][label], w)

    actual = reference.all_syndromes(m, length, numerator=3*a, denominator=3*d)
    assert actual["rows"] == rows
    assert actual["total_mass"] == sum(sum(row["masses"]) for row in rows) == d**code.n
    unrestricted = restricted = reversals = impossible = 0
    for row in rows:
        masses, minima = row["masses"], row["class_minima"]
        if not any(masses):
            impossible += 1
            continue
        winners = {i for i in classes if masses[i] == max(masses)}
        lightest = {i for i in classes if minima[i] == min(minima)}
        reversals += winners.isdisjoint(lightest)
        unrestricted += max(masses)
        restricted += max(masses[i] for i in lightest)
    assert actual["map_success_mass"] == unrestricted
    assert actual["best_minimum_success_mass"] == restricted
    assert actual["strict_reversals"] == reversals
    assert actual["impossible_observations"] == impossible


def test_strict_loss_even_with_best_minimum_tie_breaking(reference):
    result = reference.all_syndromes(3, 3, numerator=1, denominator=4)
    assert len(result["rows"]) == 4096
    row = result["rows"][85]
    assert row["class_minima"] == [4, 5, 4, 4, 5, 3, 5, 5]
    assert row["masses"][0] == 17_069_126_713_344 > max(row["masses"][1:])
    assert row["masses"][5] == 14_509_366_050_816
    assert result["strict_reversals"] == 295
    assert result["impossible_observations"] == 0
    assert result["total_mass"] == 4**29
    assert result["map_success_mass"] == 60_301_284_665_720_832
    assert result["best_minimum_success_mass"] == 59_829_323_676_254_208


def test_bounds_before_matrix_construction(reference, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("admission failure reached matrix construction")

    table = reference.all_syndromes
    # N=7, 16 states, reduced denominator 4, 15 mass bits and 4 weight bits.
    p = dict(numerator=2, denominator=8)
    limits = dict(max_states=16, max_work=112, max_bits=304, max_mass_bits=15)
    assert table(2, 2, **p, **limits)["total_mass"] == 4**7
    monkeypatch.setattr(reference, "simplex_check", forbidden)
    for m, length in ((True, 2), (2, 2.0), (2.0, 3), (1, 3), (3, 1), (1 << 100, 2), (3, 1 << 100)):
        with pytest.raises(ValueError):
            table(m, length, **p)
    for a, d in ((True, 1), (1, True), (1.0, 4), (1, 4.0), (0, 0), (-1, 2), (3, 2), (1, 2**63)):
        with pytest.raises(ValueError, match="probability"):
            table(2, 2, numerator=a, denominator=d)
    for name, required in limits.items():
        for invalid in (True, -1, 0, float(required), 2**63, required-1):
            with pytest.raises(ValueError, match=name):
                table(2, 2, **p, **{name: invalid})
    with pytest.raises(ValueError, match="max_bits"):
        table(3, 4, numerator=1, denominator=2**62)


def test_rejects_lost_mass(reference, monkeypatch):
    monkeypatch.setattr(reference, "_convolve", lambda _, n, p: ([0]*n, [0]*n))
    with pytest.raises(ArithmeticError, match="total mass"):
        reference.all_syndromes(2, 2, numerator=1, denominator=4)
