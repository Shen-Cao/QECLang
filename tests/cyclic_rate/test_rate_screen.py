"""Domains, exact gcd classes and target counts under shared verification limits."""
from copy import deepcopy
from dataclasses import replace

import pytest

from qeclang.constructions.cyclic_rate import CyclicRateSpec, certify_cyclic_rate
from qeclang.experiments.rate_screen import RateScreenLimits, check_rate_screen, producer, screen_cyclic_rate


SPEC = CyclicRateSpec(24, 4, 4, 6)
CAPS = RateScreenLimits()


def test_domain_overlap_uses_tighter_ceiling_once():
    spec = SPEC
    census = certify_cyclic_rate(spec)
    row = screen_cyclic_rate(spec, target=9, census=census)
    assert row["census_origin"] == "imported" and row["status"] == "screened"
    assert [g["upper_bound"] for g in row["groups"]] == [8, 12]
    assert row["remaining_anchored_pairs"] == 451**2 - 115**2
    assert row["remaining_pairs"] == 36*(451**2 - 115**2)
    census["histogram"].clear()
    checked = check_rate_screen(spec, row, target=9)
    assert checked["status"] == "checked" and checked["verdict"] == "unresolved"
    assert checked["remaining_anchored_pairs"] == row["remaining_anchored_pairs"]
    checked["groups"][0]["maps"].clear()
    assert row["groups"][0]["maps"]
    assert check_rate_screen(spec, row, target=10)["status"] == "invalid_record"


def test_symmetry_compression_is_verified_without_discovery_or_classical_search(monkeypatch):
    spec = CyclicRateSpec(7, 3, 3, 6)
    row = screen_cyclic_rate(spec, target=5)

    def forbidden(*args, **kwargs):
        pytest.fail("reader invoked discovery")

    for name in ("certify_cyclic_rate", "group_divisors", "certify_divisor_bound"):
        monkeypatch.setattr(producer, name, forbidden)
    reviewed = check_rate_screen(spec, row)
    assert reviewed["status"] == "checked"
    assert len(reviewed["groups"]) == 1 and len(reviewed["groups"][0]["maps"]) == 2
    assert reviewed["usage"]["candidates"] == 0


def test_no_forced_factor_uses_width_and_zero_dimension_stays_separate():
    spec = CyclicRateSpec(6, 3, 3, 0)
    row = screen_cyclic_rate(spec, target=12)
    assert row["positive_anchored_pairs"] == row["remaining_anchored_pairs"] == 16
    assert row["groups"][0]["bound"] is None and row["upper_bound"] == 12
    assert row["verdict"] == "unresolved"
    row = screen_cyclic_rate(spec, target=13)
    assert check_rate_screen(spec, row)["verdict"] == "ruled_out"
    free = CyclicRateSpec(1, 0, 0, 0)
    checked = check_rate_screen(free, screen_cyclic_rate(free, target=2))
    assert checked["upper_bound"] == 1 and checked["positive_pairs"] == 1
    unit = CyclicRateSpec(5, 1, 1, 0)
    empty = check_rate_screen(unit, screen_cyclic_rate(unit, target=1))
    assert empty["verdict"] == "empty" and empty["upper_bound"] is None


def test_producer_refusals_and_independent_cumulative_quotas():
    row = screen_cyclic_rate(SPEC, target=9)
    review = check_rate_screen(SPEC, row)
    for attr, key in (("max_action_steps", "action_steps"), ("max_class_steps", "class_steps")):
        smaller = replace(CAPS, **{attr: row["usage"][key]-1})
        partial = screen_cyclic_rate(SPEC, target=9, limits=smaller)
        assert partial["status"] == "budget_exhausted" and not partial["groups"]
        assert check_rate_screen(SPEC, partial)["status"] == "no_evidence"
        short = replace(CAPS, **{attr: review["usage"][key]-1})
        limited = check_rate_screen(SPEC, row, limits=short)
        assert limited["status"] == "budget_exhausted" and limited["verdict"] is None
    short = replace(CAPS, bound=replace(CAPS.bound, max_steps=review["usage"]["bound_steps"]-1))
    assert check_rate_screen(SPEC, row, limits=short)["status"] == "budget_exhausted"
    none = replace(CAPS, bound=replace(CAPS.bound, max_steps=0))
    fallback = screen_cyclic_rate(SPEC, target=9, limits=none)
    verified = check_rate_screen(SPEC, fallback, limits=none)
    assert verified["status"] == "checked" and verified["upper_bound"] == 48
    assert verified["remaining_pairs"] == verified["positive_pairs"]


@pytest.mark.parametrize("edit", [
    lambda r: r.update(verdict="ruled_out"), lambda r: r.update(remaining_pairs=True),
    lambda r: r.update(upper_bound=8), lambda r: r.update(target=0),
    lambda r: r["groups"].pop(), lambda r: r["groups"][0].update(bound=None),
    lambda r: r["groups"][0]["maps"][0].__setitem__(1, False),
    lambda r: r["groups"][0]["representative"].update(anchored=False),
    lambda r: r["groups"][1]["bound"].update(target=10),
    lambda r: r["groups"][0]["bound"].update(word="0x1"),
    lambda r: r["usage"].update(candidates=0), lambda r: r["usage"].update(bound_steps=0),
    lambda r: r["usage"].update(census_steps=0), lambda r: r.update(census_origin="imported"),
    lambda r: r["census"]["classes"].pop(), lambda r: r["census"]["domains"].reverse(),
])
def test_inconsistent_screens_do_not_release_coverage(edit):
    row = deepcopy(screen_cyclic_rate(SPEC, target=9))
    edit(row)
    read = check_rate_screen(SPEC, row)
    assert read["status"] == "invalid_record" and not read["groups"]
    assert read["positive_pairs"] is read["remaining_pairs"] is read["upper_bound"] is None
