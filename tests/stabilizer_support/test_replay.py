"""Compare subspace products with literal multiplication of signed Paulis."""
from collections import Counter
from dataclasses import replace
from itertools import combinations, product
from math import comb

import pytest

from qeclang.algebra import BinaryMatrix
from qeclang.algebra.polynomial import WorkLimitExceeded
from qeclang.analysis.stabilizer_support.model import SupportLimits, usage
from qeclang.analysis.stabilizer_support.replay import replay_profile
from qeclang.codes import CSSCode, Pauli, StabilizerCode
from qeclang.constructions import five_qubit, shor, steane


def _literal(code):
    group = {Pauli(0, 0)}
    for generator in code.generators:
        group.update([word * generator for word in group])
    minimum = min((word.weight for word in group if word.weight), default=None)
    light = [word for word in group if word.weight == minimum]
    supports = Counter(word.x | word.z for word in light)
    overlap = Counter(((left.x | left.z) & (right.x | right.z)).bit_count()
                      for left, right in combinations(light, 2))
    return dict(n=code.n, k=code.n - (len(group).bit_length() - 1), minimum_weight=minimum,
                multiplicity=len(light), supports=[[hex(s), c] for s, c in sorted(supports.items())],
                intersections=[[i, c] for i, c in sorted(overlap.items())])


def _read(code, **caps):
    return replay_profile(code, SupportLimits(**caps), usage())


def test_all_commuting_three_site_pairs_with_dependencies():
    for a, b, c, d in product(range(8), repeat=4):
        if any((x & z).bit_count() % 2 for x in (a, b) for z in (c, d)):
            continue
        css = CSSCode(BinaryMatrix((a, b, a ^ b, 0, b), 3), BinaryMatrix((c ^ d, c, d), 3))
        signed = css.to_stabilizer()
        assert _read(css) == _read(signed) == _literal(signed)


def test_full_signed_span_even_for_a_css_presentation(monkeypatch):
    code = steane()
    signed = code.to_stabilizer()
    expected = _literal(signed)

    def forbidden(*args, **kwargs):
        pytest.fail("reader relied on a producer or cached row basis")

    for method in ("rank", "row_basis", "rref"):
        monkeypatch.setattr(BinaryMatrix, method, forbidden)
    for name in ("basis", "checks", "rank"):
        monkeypatch.setattr(StabilizerCode, name, property(forbidden))
    ledger = usage()
    assert replay_profile(code, SupportLimits(), ledger) == expected
    assert ledger["words"] == 14 and ledger["peak_table_entries"] == 2
    assert replay_profile(signed, SupportLimits(), ledger) == expected
    assert ledger["words"] == 14 + 63 and ledger["peak_table_entries"] == 8
    assert ledger["pairs"] == 2 * (comb(7, 2) + 7)
    assert expected["intersections"] == [[2, 189], [4, 21]]


def test_phase_sensitive_dependencies_and_non_css_generators():
    a, b, c = map(Pauli.from_label, ("-XZI", "ZXZ", "IZX"))
    mixed = StabilizerCode(3, (a, b, c, a * b, a * b * c, b))
    for code in (mixed, five_qubit(), shor().to_stabilizer()):
        assert _read(code) == _literal(code)
    assert _read(five_qubit())["intersections"] == [[3, 90], [4, 15]]


def test_zero_overlap_and_coincident_support_pairs_are_distinct_bins():
    matrix = BinaryMatrix((3, 12, 48), 6)
    code = CSSCode(matrix, matrix)
    expected = dict(n=6, k=0, minimum_weight=2, multiplicity=9,
                    supports=[["0x3", 3], ["0xc", 3], ["0x30", 3]],
                    intersections=[[0, 27], [2, 9]])
    assert _read(code, max_pairs=6) == _read(code.to_stabilizer(), max_pairs=6) == expected
    with pytest.raises(WorkLimitExceeded, match="max_pairs"):
        _read(code, max_pairs=5)


def test_transient_overflow_is_forgotten_when_a_lighter_word_appears():
    same_sector = CSSCode(BinaryMatrix((3, 12, 16), 5), BinaryMatrix((), 5))
    later_sector = CSSCode(BinaryMatrix((3, 12), 5), BinaryMatrix((16,), 5))
    for code in (same_sector, later_sector, same_sector.to_stabilizer()):
        result = _read(code, max_supports=1, max_pairs=0)
        assert result["minimum_weight"] == 1 and result["supports"] == [["0x10", 1]]
        assert result["multiplicity"] == 1 and result["intersections"] == []


def test_trivial_group_does_not_allocate_a_table_or_an_ambient_mask():
    for n in (0, 6, 1 << 40):
        for code in (StabilizerCode(n, ()), CSSCode(BinaryMatrix((), n), BinaryMatrix((), n))):
            result = _read(code, max_axis=n, max_matrix_bits=0, max_words=0, max_supports=0,
                           max_pairs=0, max_table_entries=0)
            assert result == dict(n=n, k=n, minimum_weight=None, multiplicity=0,
                                  supports=[], intersections=[])


def test_exponential_work_and_table_limits_precede_enumeration():
    for rank, limits in ((1024, SupportLimits()), (6, SupportLimits(max_table_entries=7))):
        code = CSSCode(BinaryMatrix.identity(rank), BinaryMatrix((), rank))
        ledger = usage()
        with pytest.raises(WorkLimitExceeded, match="max_words|max_table_entries"):
            replay_profile(code, limits, ledger)
        assert ledger["words"] == ledger["pairs"] == ledger["peak_table_entries"] == 0


def test_exact_and_shared_caps_apply_to_every_visit():
    code = CSSCode(BinaryMatrix.identity(6), BinaryMatrix((), 6))
    ledger = usage()
    expected = replay_profile(code, SupportLimits(), ledger)
    limits = SupportLimits(max_words=63, max_pairs=15, max_supports=6, max_table_entries=8,
                           max_steps=ledger["steps"])
    assert replay_profile(code, limits, usage()) == expected
    for name in ("max_words", "max_pairs", "max_supports", "max_table_entries", "max_steps"):
        with pytest.raises(WorkLimitExceeded, match=name):
            replay_profile(code, replace(limits, **{name: getattr(limits, name) - 1}), usage())
    for name in ("max_words", "max_pairs", "max_steps"):
        with pytest.raises(WorkLimitExceeded, match=name):
            replay_profile(code, SupportLimits(**{name: 2 * getattr(limits, name) - 1}), ledger.copy())
