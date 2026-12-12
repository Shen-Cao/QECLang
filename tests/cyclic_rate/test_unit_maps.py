"""Physical, algebraic and resource controls for unit-related divisor domains."""
from copy import deepcopy

import pytest

from qeclang.algebra.polynomial import ArithmeticBudget, WorkLimitExceeded
from qeclang.constructions.cyclic_domain import CyclicDivisorSpec, build_cyclic_domain
from qeclang.constructions.cyclic_rate import CyclicRateSpec, certify_cyclic_rate, units
from qeclang.experiments.study import _candidate


def _domains(order, weight, floor):
    result = certify_cyclic_rate(CyclicRateSpec(order, weight, weight, floor))
    assert result["status"] == "certified"
    return result["domains"]


def _image(lift, unit, order):
    a, b = ([unit * i % order for i, in seed.rows[0][0].terms] for seed in (lift.a, lift.b))
    return _candidate(a, b, order)


@pytest.mark.parametrize("order,floor", [(7, 6), (14, 12)])
def test_unit_maps_all_anchored_physical_members_including_repeated_roots(order, floor):
    domains = _domains(order, 3, floor)
    rows = units.group_divisors(order, domains, ArithmeticBudget())
    assert rows == [[[0, 1, 1], [1, 3, 5]]]
    assert units.check_divisor_groups(order, domains, rows, ArithmeticBudget()) is None
    left, right = [build_cyclic_domain(CyclicDivisorSpec(order, int(d["divisor"], 16), 3, 3))
                   for d in domains]
    _, unit, inverse = rows[0][1]
    destinations = set()
    for rank in range(left.size):
        source = left.select(rank)
        image = _image(source, unit, order)
        destinations.add(right.rank(image))
        assert _image(image, inverse, order) == source
    assert destinations == set(range(right.size))


def test_actual_high_rate_partitions():
    domains = _domains(63, 5, 28)
    groups = units.group_divisors(63, domains, ArithmeticBudget())
    assert len(domains) == 38 and len(groups) == 9
    assert [g[0][0] for g in groups] == [0, 1, 2, 3, 16, 18, 19, 21, 36]
    assert domains[14]["divisor"] == "0x7c39" and [14, 5, 38] in groups[3]
    units.check_divisor_groups(63, domains, groups, ArithmeticBudget())
    domains = _domains(24, 4, 6)
    assert units.group_divisors(24, domains, ArithmeticBudget()) == [[[0, 1, 1]], [[1, 1, 1]]]


def test_checker_needs_both_inclusions_and_no_discovery(monkeypatch):
    domains = _domains(7, 3, 6)
    groups = units.group_divisors(7, domains, ArithmeticBudget())
    calls = []
    remainder = units.poly_mod

    def track(image, divisor, *, budget):
        calls.append((image, divisor))
        return remainder(image, divisor, budget=budget)

    def forbidden(*args, **kwargs):
        pytest.fail("verifier called a gcd or orbit-discovery procedure")

    for name in ("gcd", "poly_gcd", "group_divisors"):
        monkeypatch.setattr(units, name, forbidden)
    monkeypatch.setattr(units, "poly_mod", track)
    units.check_divisor_groups(7, domains, groups, ArithmeticBudget())
    assert calls[-2:] == [(0xd, 0xd), (0xb, 0xb)]
    # A finer partition is a valid certificate of the stated maps.
    units.check_divisor_groups(7, domains, [[[0, 1, 1]], [[1, 1, 1]]], ArithmeticBudget())


def test_empty_list_order_one_and_reduction_of_the_modulus_itself():
    assert units.group_divisors(1, [], ArithmeticBudget()) == []
    units.check_divisor_groups(1, [], [], ArithmeticBudget())
    domains = _domains(1, 0, 2)
    assert units.group_divisors(1, domains, ArithmeticBudget()) == [[[0, 0, 0]]]
    units.check_divisor_groups(1, domains, [[[0, 0, 0]]], ArithmeticBudget())
    with pytest.raises(ValueError):
        units.check_divisor_groups(1, domains, [[[0, 1, 1]]], ArithmeticBudget())
    # Two occurrences of the same domain have distinct positions. Both
    # coefficients of x^6+1 map to the same site and cancel in the quotient.
    repeated = _domains(6, 0, 12) * 2
    assert units.group_divisors(6, repeated, ArithmeticBudget()) == [[[0, 1, 1], [1, 1, 1]]]
    units.check_divisor_groups(6, repeated, [[[0, 1, 1], [1, 5, 5]]], ArithmeticBudget())


@pytest.mark.parametrize("bad", [
    [], [[]], [[[0, 1, 1]]], [[[1, 1, 1]], [[0, 1, 1]]], [[[1, 1, 1], [0, 5, 3]]],
    [[[0, 1, 1]], [[0, 1, 1]]], [[[0, 1, 1], [2, 3, 5]]], [[[0, 1, 1], [True, 3, 5]]],
    [[[0, True, 1], [1, 3, 5]]], [[[0, 2, 4], [1, 3, 5]]], [[[0, 1, 1], [1, 3, 3]]],
    [[[0, 1, 1], [1, 10, 5]]], [[[0, 1, 1], [1, 3, -2]]], [[[0, 1, 1], [1, 2, 4]]],
    [[[0, 1, 1], [1, 3, 5, 1]]], [[[0, 1, 1], (1, 3, 5)]],
])
def test_reject_unordered_missing_noncanonical_or_false_images(bad):
    with pytest.raises(ValueError):
        units.check_divisor_groups(7, _domains(7, 3, 6), bad, ArithmeticBudget())


def test_degree_and_both_populations_are_required():
    domains = _domains(7, 3, 6)
    for key, value in (("anchored", 8), ("total", 48), ("divisor", "0x3")):
        altered = deepcopy(domains)
        altered[1][key] = value
        with pytest.raises(ValueError, match="degrees or populations"):
            units.check_divisor_groups(7, altered, [[[0, 1, 1], [1, 3, 5]]], ArithmeticBudget())


def test_each_kernel_honors_a_shared_exact_boundary():
    domains = _domains(14, 3, 12)
    groups = units.group_divisors(14, domains, ArithmeticBudget())
    for function, inputs in ((units.group_divisors, (14, domains)),
                             (units.check_divisor_groups, (14, domains, groups))):
        probe = ArithmeticBudget()
        function(*inputs, probe)
        exact = ArithmeticBudget(probe.used + 5)
        exact.charge(5)
        function(*inputs, exact)
        assert exact.used == exact.max_steps
        with pytest.raises(WorkLimitExceeded):
            function(*inputs, ArithmeticBudget(probe.used - 1))
        with pytest.raises(WorkLimitExceeded):
            function(*inputs, ArithmeticBudget(0))
