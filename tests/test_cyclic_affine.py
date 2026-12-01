from itertools import product
from math import gcd

import pytest

from qeclang.constructions.cyclic_affine import (AffineLimits, _Work, _minimal_rotation,
                                                canonical_cyclic, check_cyclic_action, compare_cyclic)
from qeclang.constructions.lifted import LiftedProduct
from qeclang.symbolic import GroupAlgebraElement as G, GroupAlgebraMatrix as M


def scalar(order, a, b):
    def matrix(support):
        return M(((G.from_terms((order,), ((i,) for i in support)),),), 1, (order,))
    return LiftedProduct(matrix(a), matrix(b))


def acted(source, action):
    order = source.a.orders[0]
    u, a, b = (action[key] for key in ("unit", "shift_a", "shift_b"))
    return scalar(order, ((u * t[0] + a) % order for t in source.a.rows[0][0].terms),
                  ((u * t[0] + b) % order for t in source.b.rows[0][0].terms))


def test_minimal_rotation_against_all_small_words_and_periodic_ties():
    for size in range(1, 9):
        for word in product((1, 2, 3), repeat=size):
            expected = min(range(size), key=lambda i: word[i:] + word[:i])
            work = _Work(AffineLimits())
            assert _minimal_rotation(word, work) == expected
            assert work.steps <= 4 * size
    for word, first in (((1, 1, 2, 1), 3), ((1, 1, 1, 2, 1), 4),
                         ((2, 1, 2, 1), 1), ((1, 1, 1, 1), 0)):
        assert _minimal_rotation(word, _Work(AffineLimits())) == first


def test_exhaustive_support_pairs_match_literal_common_unit_shift_oracle():
    for order in range(1, 6):
        supports = [tuple(i for i in range(order) if (word >> i) & 1) for word in range(1 << order)]
        units = [u for u in range(order) if gcd(u, order) == 1]
        # The oracle explicitly tries every shift; it does not use gap words.
        normalized = {(u, support): min(tuple(sorted((u * x + shift) % order for x in support))
                                        for shift in range(order))
                      for u in units for support in supports}
        for a, b in product(supports, repeat=2):
            expected = min((normalized[u, a], normalized[u, b]) for u in units)
            source = scalar(order, a, b)
            result = canonical_cyclic(source)
            assert result["status"] == "canonical"
            assert result["canonical_supports"] == {"a": list(expected[0]), "b": list(expected[1])}
            canonical = scalar(order, *expected)
            assert check_cyclic_action(source, canonical, result["action"])["status"] == "verified"
            assert canonical_cyclic(canonical)["canonical_key"] == result["canonical_key"]


@pytest.mark.parametrize("order,action", [
    (1, {"unit": 0, "shift_a": 0, "shift_b": 0}),
    (6, {"unit": 5, "shift_a": 2, "shift_b": 4}),
    (8, {"unit": 3, "shift_a": 5, "shift_b": 2}),
    (9, {"unit": 2, "shift_a": 7, "shift_b": 3}),
])
def test_pair_actions_match_including_even_orders(order, action):
    source = scalar(order, sorted({i % order for i in (0, 1, 3)}),
                    sorted({i % order for i in (0, 2, 4)}))
    target = acted(source, action)
    result = compare_cyclic(source, target)
    assert result["status"] == "matched"
    assert result["source_canonical"] == result["target_canonical"]
    assert result["source_key"] == result["target_key"]
    assert check_cyclic_action(source, target, result["action"])["status"] == "verified"
    assert result == compare_cyclic(source, target)


def test_independent_units_and_sector_swaps_are_not_equivalence_shortcuts(monkeypatch):
    import qeclang.constructions.cyclic_affine as module

    source = scalar(7, (0, 1, 2), (0, 1, 2))
    target = scalar(7, (0, 1, 2), (0, 2, 4))
    # Each support separately has the same affine orbit; no common unit works.
    assert compare_cyclic(source, target)["status"] == "different_orbits"
    assert compare_cyclic(scalar(5, (), (0,)), scalar(5, (0,), ()))["status"] == "different_orbits"
    monkeypatch.setattr(module, "_key", lambda *args: "0" * 64)
    result = compare_cyclic(source, target)
    assert result["source_key"] == result["target_key"]
    assert result["status"] == "different_orbits"
    assert result["source_canonical"] != result["target_canonical"]


def test_empty_full_singleton_shortcuts_and_large_order_budget():
    for a, b in product(((), (1,), tuple(range(6))), repeat=2):
        result = canonical_cyclic(scalar(6, a, b))
        assert result["status"] == "canonical" and result["units_examined"] == 1
        assert result["reason"] == "unit_independent_supports"
        assert result["action"]["unit"] == 1
    order = 1_000_000_007
    limits = AffineLimits(max_order=order, max_terms=2, max_steps=8, max_bits=2048)
    source = scalar(order, (123,), (456,))
    result = canonical_cyclic(source, limits=limits)
    assert result["status"] == "canonical" and result["steps"] <= 8
    assert result["canonical_supports"] == {"a": [0], "b": [0]}
    assert result["action"] == {"unit": 1, "shift_a": order - 123, "shift_b": order - 456}
    stopped = canonical_cyclic(scalar(1, (), ()), limits=AffineLimits(max_steps=0))
    assert stopped["status"] == "unresolved" and stopped["canonical_key"] is None
    periodic = canonical_cyclic(scalar(6, (1, 3, 5), ()))
    assert periodic["action"] == {"unit": 1, "shift_a": 5, "shift_b": 0}


def test_supplied_action_checker_is_independent_of_discovery(monkeypatch):
    import qeclang.constructions.cyclic_affine as module

    source = scalar(8, (0, 1, 3), (0, 2, 4))
    action = {"unit": 3, "shift_a": 5, "shift_b": 2}
    target = acted(source, action)
    def forbidden(*args, **kwargs):
        raise AssertionError("action verification must not discover/canonicalize/lower")
    for name in ("canonical_cyclic", "compare_cyclic", "_canonical", "_minimal_rotation"):
        monkeypatch.setattr(module, name, forbidden)
    monkeypatch.setattr(LiftedProduct, "lower", forbidden)
    monkeypatch.setattr(M, "lower", forbidden)
    assert check_cyclic_action(source, target, action)["status"] == "verified"
    for changed in ({**action, "unit": 2}, {**action, "shift_a": 0}, {**action, "unit": True},
                    {**action, "shift_b": -1}, {**action, "shift_a": 8}, {**action, "swap": True}):
        assert check_cyclic_action(source, target, changed)["status"] == "invalid_action"


def test_refusals_never_publish_partial_canonical_keys():
    source = scalar(11, (0, 1, 3), (0, 2, 5))
    full = canonical_cyclic(source)
    for limits in (AffineLimits(max_order=10), AffineLimits(max_terms=5),
                   AffineLimits(max_bits=0), AffineLimits(max_steps=full["steps"] - 1)):
        result = canonical_cyclic(source, limits=limits)
        assert result["status"] == "unresolved"
        assert result["canonical_key"] is result["canonical_supports"] is result["action"] is None
        assert result["steps"] <= limits.max_steps
    same = canonical_cyclic(source, limits=AffineLimits(max_steps=full["steps"]))
    assert same["status"] == "canonical" and same["canonical_key"] == full["canonical_key"]


def test_pair_budget_is_cumulative_through_final_verification():
    source = scalar(9, (0, 1, 3), (0, 2, 5))
    target = acted(source, {"unit": 2, "shift_a": 1, "shift_b": 4})
    full = compare_cyclic(source, target)
    assert full["status"] == "matched"
    assert full["steps"] > full["source_steps"] + full["target_steps"]
    assert compare_cyclic(source, target, limits=AffineLimits(max_steps=full["steps"]))["status"] == "matched"
    for maximum in (full["source_steps"] + 1, full["steps"] - 1):
        result = compare_cyclic(source, target, limits=AffineLimits(max_steps=maximum))
        assert result["status"] == "unresolved"
        assert result["source_key"] is result["target_key"] is result["action"] is None
        assert result["source_canonical"] is result["target_canonical"] is None
        assert result["steps"] <= maximum
    assert compare_cyclic(source, target, limits=AffineLimits(max_terms=6))["status"] == "unresolved"


def test_scope_order_and_input_caps_precede_serialization(monkeypatch):
    import qeclang.constructions.cyclic_affine as module

    unsupported = LiftedProduct(M.zeros(1, 1, (2, 3)), M.zeros(1, 1, (2, 3)))
    assert canonical_cyclic(unsupported)["status"] == "unsupported"
    rectangular = LiftedProduct(M.zeros(0, 3, (3,)), M.zeros(1, 1, (3,)))
    assert compare_cyclic(rectangular, rectangular)["status"] == "unsupported"
    different = compare_cyclic(scalar(3, (0,), (0,)), scalar(5, (0,), (0,)))
    assert different["status"] == "different_orbits" and different["reason"] == "cyclic_order_mismatch"
    large = scalar(10**100, (), ())
    monkeypatch.setattr(module, "fingerprint", lambda *args: pytest.fail("unadmitted input was serialized"))
    result = canonical_cyclic(large)
    assert result["status"] == "unresolved" and result["steps"] == 0 and result["source"] is None
    for value in (-1, True, 1.5):
        with pytest.raises(ValueError):
            AffineLimits(max_steps=value)


def test_supplied_action_rejects_nondata_keys_before_hashing_them_again():
    source = scalar(3, (0,), (1,))
    class Key:
        used = False
        def __hash__(self):
            if self.used:
                raise AssertionError("action reader hashed a non-data object")
            self.used = True
            return 7
    action = {Key(): 1, "shift_a": 0, "shift_b": 0}
    assert check_cyclic_action(source, source, action)["status"] == "invalid_action"


def test_sector_support_sizes_separate_orbits_without_search_or_keys(monkeypatch):
    import qeclang.constructions.cyclic_affine as module

    source = scalar(7, (0, 1, 3), (0, 2))
    target = scalar(7, (0, 2), (0, 1, 3))
    monkeypatch.setattr(module, "_canonical", lambda *args: pytest.fail("size invariant ran a search"))
    result = compare_cyclic(source, target, limits=AffineLimits(max_steps=0))
    assert result["status"] == "different_orbits" and result["reason"] == "support_size_mismatch"
    assert result["steps"] == result["source_steps"] == result["target_steps"] == 0
    assert result["order"] == 7 and result["source"] and result["target"]
    assert result["source_key"] is result["target_key"] is result["action"] is None
    assert result["source_canonical"] is result["target_canonical"] is None
