from math import comb
from pathlib import Path

import pytest

from qeclang.algebra.binary import set_bits
from qeclang.decoding.simplex import decode_simplex_posterior, spectrum
from qeclang.decoding.simplex.spectrum import admit_spectra, simplex_spectra
from qeclang.decoding.walsh import WalshLimitExceeded


@pytest.fixture
def physical_oracle(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/"scripts"))
    from simplex_gap.posterior_oracle import posterior_oracle

    return posterior_oracle


def test_spectra_match_physical_stabilizer_translates(physical_oracle):
    syndrome = (0, 2, 4, 6)
    expected = physical_oracle(3, syndrome, 3, numerator=1, denominator=4)
    result = simplex_spectra(3, syndrome, 3)
    assert result == dict(schema="qeclang.simplex_spectra.v1", m=3, length=3, n=29,
                          syndrome=list(syndrome), spectra=expected["spectra"],
                          class_minima=expected["class_minima"],
                          class_minimizers=[7, 1, 2, 1, 3, 1, 1, 1],
                          work=3312, states=128, payload_bits=191937)
    assert all(sum(row) == 1 << 14 for row in result["spectra"])
    assert result["spectra"][5][3:5] == [1, 3]
    assert result["spectra"][0][3:5] == [0, 7]


def test_all_syndromes_partition_the_physical_weight_distribution(physical_oracle):
    totals = [0]*19
    for sx in range(256):
        support = list(set_bits(sx))
        expected = physical_oracle(3, support, 2, numerator=1, denominator=2)
        spectra = simplex_spectra(3, support, 2)["spectra"]
        assert spectra == expected["spectra"]
        for row in spectra:
            for weight, coefficient in enumerate(row):
                totals[weight] += coefficient
    assert totals == [comb(18, weight) for weight in range(19)]


@pytest.mark.parametrize("syndrome", [[], [0, 2, 4, 6], [1, 4, 7, 10]])
def test_evaluation_at_rational_uniform_and_pinned_priors(syndrome):
    result = simplex_spectra(3, syndrome, 3)
    for a, d in ((0, 1), (1, 10), (1, 4), (1, 2), (5, 8), (1, 1)):
        expected = decode_simplex_posterior(3, syndrome, 3, numerator=a, denominator=d)
        masses = [sum(value*a**w*(d-a)**(result["n"]-w) for w, value in enumerate(row))
                  for row in result["spectra"]]
        assert masses == expected["masses"]
        assert result["class_minima"] == expected["class_minima"]
        assert result["class_minimizers"] == expected["class_minimizers"]


def test_unpacked_coefficients_beyond_machine_width():
    result = simplex_spectra(2, [], 32)
    assert max(result["spectra"][0]) > 2**64
    assert all(sum(row) == 1 << 93 for row in result["spectra"])
    assert simplex_spectra(3, []) == simplex_spectra(3, [], 4)


def test_admission_precedes_syndrome_arrays_and_transfer(monkeypatch):
    exact = dict(max_sites=29, max_degree=29, max_states=128, max_work=3312, max_bits=191937)
    policy = admit_spectra(3, 3, **exact)
    assert policy["count_bits"] == 22 and policy["packed_bits"] == 660
    assert simplex_spectra(3, [], 3, **exact)["payload_bits"] == policy["payload_bits"]
    monkeypatch.setattr(spectrum, "_split", lambda *args: pytest.fail("started allocation"))
    for name, limit in exact.items():
        with pytest.raises(WalshLimitExceeded, match=name):
            simplex_spectra(3, [], 3, **{name: limit-1})
        for value in (True, -1, 1.5, 2**63):
            with pytest.raises(ValueError):
                admit_spectra(3, 3, **{name: value})
    with pytest.raises(ValueError, match="max_degree"):
        admit_spectra(3, 3, max_degree=4097)
    with pytest.raises(WalshLimitExceeded, match="max_sites"):
        simplex_spectra(10**90, [])
    with pytest.raises(WalshLimitExceeded, match="max_states"):
        simplex_spectra(18, [], 2)
    with pytest.raises(WalshLimitExceeded, match="max_degree"):
        simplex_spectra(3, [], 47)
    with pytest.raises(WalshLimitExceeded, match="max_bits"):
        simplex_spectra(4, [])


def test_invalid_inputs_precede_transfer(monkeypatch):
    monkeypatch.setattr(spectrum, "_transfer", lambda *args: pytest.fail("started transfer"))
    for m, length in ((True, 2), (2, False), (1, 2), (2, 1)):
        with pytest.raises(ValueError):
            simplex_spectra(m, [], length)
    for support in (None, [False], [0, 0], [1, 0], [-1], [12]):
        with pytest.raises(ValueError):
            simplex_spectra(3, support, 3)


@pytest.mark.parametrize("field", [0, 1, 2])
def test_transfer_mass_minimum_and_count_are_checked(monkeypatch, field):
    transfer = spectrum._transfer

    def inconsistent(policy, slices):
        cells = transfer(policy, slices)
        first = list(cells[0])
        first[field] += 1
        cells[0] = tuple(first)
        return cells

    monkeypatch.setattr(spectrum, "_transfer", inconsistent)
    with pytest.raises(ArithmeticError, match="spectrum"):
        simplex_spectra(2, [])
