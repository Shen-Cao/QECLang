from importlib import import_module
from pathlib import Path

import pytest

from qeclang.algebra.binary import BinaryMatrix, set_bits
from qeclang.codes import CSSCode
from qeclang.constructions.simplex_product import simplex_repetition


@pytest.fixture
def reference(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "scripts"))
    return import_module("simplex_gap.posterior_oracle")


@pytest.mark.parametrize(("m", "length"), [(2, 2), (2, 3), (2, 4), (3, 2)])
def test_all_fibers_against_unrestricted_physical_sweep(reference, m, length):
    code = simplex_repetition(m, length).to_packed()
    spectra = [[[0]*(code.n+1) for _ in range(1 << m)] for _ in range(1 << code.hx.nrows)]
    masses = [[0]*(1 << m) for _ in spectra]
    # Read each bit at its physical VV positions, including the final slice.
    blocks = [range(i*length, (i+1)*length) for i in (0, 1, 3)[:m]]
    for word in range(1 << code.n):
        sx = code.hx.matvec(word)
        label = sum((sum((word >> i) & 1 for i in block) % 2) << j
                    for j, block in enumerate(blocks))
        w = word.bit_count()
        spectra[sx][label][w] += 1
        masses[sx][label] += 2**w * 3**(code.n-w)
    for sx, expected in enumerate(spectra):
        result = reference.posterior_oracle(m, list(set_bits(sx)), length,
                                            numerator=6, denominator=15)
        assert result["spectra"] == expected
        assert result["masses"] == masses[sx]
        assert result["class_minima"] == [next(i for i, c in enumerate(s) if c) for s in expected]
        assert result["words"] == sum(map(sum, expected)) == 1 << (code.n-code.hx.nrows)
    assert sum(map(sum, masses)) == 5**code.n


def test_unique_lightest_correction_loses_to_another_class(reference):
    result = reference.posterior_oracle(3, (0, 2, 4, 6), 3,
                                        numerator=1, denominator=4, max_words=1 << 17)
    assert result["words"] == 1 << 17
    assert [sum(s) for s in result["spectra"]] == [1 << 14]*8
    assert result["class_minima"] == [4, 5, 4, 4, 5, 3, 5, 5]
    assert result["spectra"][5][3] == 1
    assert result["spectra"][0][4] == 7
    masses = result["masses"]
    assert masses[0] == 17_069_126_713_344 > max(masses[1:])
    assert masses[5] == 14_509_366_050_816


def test_uniform_and_deterministic_noise(reference):
    oracle = reference.posterior_oracle
    assert oracle(2, [0], 2, numerator=3, denominator=6)["masses"] == [8]*4
    assert oracle(2, [], 2, numerator=0, denominator=6)["masses"] == [1, 0, 0, 0]
    assert oracle(2, [0], 2, numerator=0, denominator=6)["masses"] == [0]*4
    # The all-ones word on the length-three product has odd parity in both VV blocks.
    assert oracle(2, [1], 3, numerator=6, denominator=6)["masses"] == [0, 0, 0, 1]


def test_labels_must_be_constant_on_stabilizer_cosets(reference, monkeypatch):
    code = simplex_repetition(2, 2).to_packed()
    # Replace a stabilizer with the logical Z on VV sites 0 and 2, preserving rank.
    hz = BinaryMatrix(code.hz.rows[1:] + (0b101,), code.n)
    alternate = CSSCode(code.hx, hz)
    assert alternate.k == code.k
    monkeypatch.setattr(reference, "hypergraph_product", lambda *_: alternate)
    with pytest.raises(ArithmeticError, match="cosets"):
        reference.posterior_oracle(2, [], 2, numerator=1, denominator=4)


def test_invalid_inputs_fail_before_setup(reference, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("unexpected matrix construction")

    monkeypatch.setattr(reference, "simplex_check", forbidden)
    oracle = reference.posterior_oracle
    p = dict(numerator=1, denominator=4)
    for m, length in ((True, 2), (2.0, 3), (3, 2.0), (2, 1), (2, 5), (1 << 100, 2), (3, 1 << 100)):
        with pytest.raises(ValueError):
            oracle(m, [], length, **p)
    for sx in (None, 0, range(2), [False], [1.0], [-1], [12], [1, 0], [1, 1], [0]*13):
        with pytest.raises(ValueError):
            oracle(3, sx, 3, **p)
    for a, d in ((True, 4), (1, True), (1.0, 4), (0, 0), (0, -1), (-1, 2), (3, 2), (0, 2**63)):
        with pytest.raises(ValueError, match="probability"):
            oracle(3, [], 3, numerator=a, denominator=d)
    for limit in (True, -1, 0, 1.0, 2**63, (1 << 17)-1):
        with pytest.raises(ValueError, match="max_words"):
            oracle(3, [], 3, max_words=limit, **p)
    with pytest.raises(ValueError, match="max_words"):
        oracle(3, [], 4, **p)
