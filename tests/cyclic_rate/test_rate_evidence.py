"""Rate filters, repeated-root signatures and independent weighted census checks."""
from copy import deepcopy
from dataclasses import replace
from math import comb

import pytest

from qeclang.constructions.cyclic_rate import (
    CyclicRateSpec, RateLimits, certify_cyclic_rate, check_cyclic_rate, recount, residues,
)


BASE = CyclicRateSpec(24, 4, 4, 6)
CAPS = RateLimits()


def _check(spec):
    row = certify_cyclic_rate(spec)
    checked = check_cyclic_rate(spec, row)
    assert row["status"] == "certified" and checked["status"] == "checked"
    for key in ("seed_a", "seed_b", "classes", "histogram", "domains", "eligible_pairs", "eligible_anchored_pairs"):
        assert row[key] == checked[key]
    assert sum(v["total"] for v in row["classes"]) == comb(spec.order, spec.weight_a)*comb(spec.order, spec.weight_b)
    assert sum(v["anchored"] for v in row["histogram"]) == row["anchored_pairs"]
    return row


def test_overlap_between_dimension_domains_uses_disjoint_exact_gcd_counts():
    row = _check(BASE)
    assert [d["divisor"] for d in row["domains"]] == ["0x9", "0xf"]
    assert [d["anchored"] for d in row["domains"]] == [427**2, 451**2]
    assert row["eligible_anchored_pairs"] == 427**2 + 451**2 - 115**2
    assert row["eligible_pairs"] == 36 * row["eligible_anchored_pairs"]
    assert _check(replace(BASE, min_k=5))["domains"] == row["domains"]


@pytest.mark.parametrize("spec", [
    CyclicRateSpec(1, 0, 0), CyclicRateSpec(1, 1, 1, 0), CyclicRateSpec(7, 0, 3, 0),
    CyclicRateSpec(10, 5, 0, 20), CyclicRateSpec(24, 2, 3), CyclicRateSpec(63, 1, 63, 2),
    CyclicRateSpec(128, 2, 128, 100), CyclicRateSpec(512, 2, 2, 512),
])
def test_zero_full_and_repeated_root_inputs(spec):
    row = _check(spec)
    assert all(entry["k"] % 2 == 0 for entry in row["classes"])
    assert bool(row["domains"]) == bool(row["eligible_pairs"])


def test_complete_factor_power_counts_do_not_collapse_repeated_roots():
    row = _check(CyclicRateSpec(8, 2, 2, 4))
    assert row["classes"] == [
        {"gcd": "0x3", "k": 2, "anchored": 40, "total": 640},
        {"gcd": "0x5", "k": 4, "anchored": 8, "total": 128},
        {"gcd": "0x11", "k": 8, "anchored": 1, "total": 16},
    ]
    assert row["domains"] == [{"divisor": "0x5", "anchored": 9, "total": 144}]


def test_reader_needs_neither_factorization_nor_producer_supports(monkeypatch):
    row = certify_cyclic_rate(BASE)

    def forbid(*args):
        pytest.fail("unexpected factorization or packed support enumeration")

    for method in ("factor_squarefree", "combinations", "_decode", "_prepare"):
        monkeypatch.setattr(residues, method, forbid)
    result = check_cyclic_rate(BASE, row)
    assert result["status"] == "checked"
    assert result["steps"] != row["steps"]


def test_preflight_and_exact_work_boundaries(monkeypatch):
    full = certify_cyclic_rate(BASE)
    read = check_cyclic_rate(BASE, full)
    for method, args, baseline, status in (
        (certify_cyclic_rate, (BASE,), full, "certified"),
        (check_cyclic_rate, (BASE, full), read, "checked"),
    ):
        exact = replace(CAPS, max_steps=baseline["steps"])
        assert method(*args, limits=exact)["status"] == status
        for cap in (replace(CAPS, max_steps=baseline["steps"]-1),
                    replace(CAPS, max_products=full["products"]-1), replace(CAPS, max_groups=1)):
            partial = method(*args, limits=cap)
            assert partial["status"] == "budget_exhausted" and partial["histogram"] is None

    def forbid(*args):
        pytest.fail("entered census despite input cap")

    monkeypatch.setattr(recount, "_words", forbid)
    monkeypatch.setattr(residues, "_prepare", forbid)
    for cap in (replace(CAPS, max_order=23), replace(CAPS, max_terms=3),
                replace(CAPS, max_supports=1770), replace(CAPS, max_bits=1)):
        refused = certify_cyclic_rate(BASE, limits=cap)
        assert refused["status"] == "budget_exhausted" and refused["eligible_pairs"] is None
        assert check_cyclic_rate(BASE, refused)["status"] == "no_evidence"
        assert check_cyclic_rate(BASE, full, limits=cap)["status"] == "budget_exhausted"


@pytest.mark.parametrize("alter", [
    lambda r: r.update(steps=False), lambda r: r["spec"].update(min_k=5),
    lambda r: r["histogram"].reverse(), lambda r: r["classes"][0].update(k=4),
    lambda r: r["domains"].pop(), lambda r: r["domains"][0].update(anchored=0),
    lambda r: r.update(eligible_pairs=13821840), lambda r: r.update(supports_examined=True),
    lambda r: r["limits"].update(max_groups=1), lambda r: r["limits"].update(max_steps=0),
])
def test_altered_profiles_release_no_claims(alter):
    altered = deepcopy(certify_cyclic_rate(BASE))
    alter(altered)
    read = check_cyclic_rate(BASE, altered)
    assert read["status"] == "invalid_record"
    assert read["classes"] is read["histogram"] is read["eligible_pairs"] is None


@pytest.mark.parametrize("key,value", [("min_k", -1), ("min_k", True), ("min_k", 49),
                                       ("order", 0), ("weight_a", 25), ("weight_b", 1.0)])
def test_specification_rejects_invalid_integer_fields(key, value):
    with pytest.raises(ValueError):
        CyclicRateSpec.from_dict({**BASE.to_dict(), key: value})
