"""Cross-check the standalone equal-half proof against all small physical words."""
from importlib import import_module
from itertools import product
from pathlib import Path

import pytest


@pytest.fixture
def reference(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    return import_module("rate_optimum.check_126")


def _oracle(order, same, opposite):
    span = {0}
    for row in same:
        span.update([word ^ row for word in span])
    logicals = {word for word in range(1 << (2 * order)) if word not in span
                and all((word & check).bit_count() % 2 == 0 for check in opposite)}
    return len(span).bit_length() - 1, logicals


def test_attaining_pair_has_a_free_affine_orbit(reference):
    assert reference.affine_population() == {"units": 36, "anchored": 900, "unrestricted": 142884}


def test_every_odd_seed_pair_through_order_five(reference):
    for order in range(1, 6):
        supports = [tuple(i for i in range(order) if mask >> i & 1)
                    for mask in range(1 << order) if mask.bit_count() % 2]
        for a, b in product(supports, repeat=2):
            hx, hz = reference.literal_checks(order, a, b)
            for same, opposite in ((hx, hz), (hz, hx)):
                rank, logicals = _oracle(order, same, opposite)
                minimum = min(map(int.bit_count, logicals), default=2 * order + 1)
                for through in range(1, min(9, 2 * order) + 1):
                    if minimum <= through:
                        with pytest.raises(reference.LogicalFound) as error:
                            reference.verify_sector(order, same, opposite, through)
                        word = error.value.word
                        assert word in logicals and word.bit_count() <= through
                    else:
                        result = reference.verify_sector(order, same, opposite, through)
                        assert result["rank"] == rank
                        assert len(result["layers"]) == through // 2


def test_periodic_syndrome_requires_every_minimizing_rotation(reference):
    hx, hz = reference.literal_checks(3, (0, 1, 2), (0,))
    first, second = reference.verify_sector(3, hz, hx, 4)["layers"]
    assert first["periodic_halves"] == 1 and first["stabilizer_differences"] == 2
    assert second["zero_syndrome_halves"] == 2
    # Without those stabilizers, only translates of the *same* anchored
    # singleton collide. Keeping just one minimizing shift would miss them.
    with pytest.raises(reference.LogicalFound) as error:
        reference.verify_sector(3, (0, 0, 0), hx, 2)
    assert error.value.word in (0b011, 0b101, 0b110)


def test_missing_covariance_or_parity_cannot_be_skipped(reference):
    hx, hz = reference.literal_checks(3, (0, 1), (1,))
    with pytest.raises(ValueError, match="odd syndrome"):
        reference.verify_sector(3, hz, hx, 2)
    with pytest.raises(ValueError, match="translation"):
        reference.verify_sector(3, hz, (hx[1], hx[0], hx[2]), 2)


def test_fixed_rows_ranks_and_both_weight_ten_witnesses(reference):
    hx, hz = reference.literal_checks(63, reference.A, reference.B)
    assert hx[0] == sum(1 << i for i in (0, 33, 35, 57, 62, 63, 76, 103, 111, 123))
    assert hz[0] == sum(1 << i for i in (0, 3, 15, 23, 50, 63, 64, 69, 91, 93))
    assert all((x & z).bit_count() % 2 == 0 for x, z in product(hx, hz))
    for same, opposite, word, partner in (
        (hz, hx, 0x1020210000000000000700000821, 0x18b6518557419),
        (hx, hz, 0x2080000700000008000004202040000, 0xc17550c5368c0008000000000000000),
    ):
        sector = reference.verify_sector(63, same, opposite, 5)
        assert sector["rank"] == 48 and sector["column_weights"] == [5]
        assert [item["anchored_halves"] for item in sector["layers"]] == [2, 249]
        witness = reference._witness(word, partner, same, opposite)
        assert (witness["weight"], witness["dual_weight"], witness["overlap"]) == (10, 22, 3)
        with pytest.raises(ValueError):
            reference._witness(word ^ 1, partner, same, opposite)
        with pytest.raises(ValueError):
            reference._witness(word, 0, same, opposite)
