from dataclasses import replace
from itertools import product
from math import prod

import pytest

from qeclang.analysis import binomial_distance as metric
from qeclang.analysis import binomial_lattice as lattice
from qeclang.analysis.binomial_logical_check import check_binomial_logical, to_native_binomial_witness
from qeclang.analysis.binomial_logicals import certify_binomial_logical
from qeclang.analysis.distance import css_distance
from qeclang.constructions import LiftedProduct
from qeclang.symbolic import GroupAlgebraElement, GroupAlgebraMatrix


def lifted(orders, p, q, *, first=None, second=None):
    zero = (0,) * len(orders)
    def entry(origin, step):
        image = tuple((x+y) % m for x, y, m in zip(origin, step, orders))
        value = GroupAlgebraElement.from_terms(orders, (origin, image))
        return GroupAlgebraMatrix(((value,),), 1, orders)
    return LiftedProduct(entry(zero if first is None else first, p), entry(zero if second is None else second, q))


def forbidden(*args, **kwargs):
    raise AssertionError("unexpected reduction, physical materialization or unadmitted source fingerprint")


@pytest.mark.parametrize("orders", [(2,2), (2,3), (3,3), (2,2,2), (1,2,3)])
def test_product_distance_on_packed_physical_codes_with_shifted_origins(orders):
    vectors = list(product(*(range(m) for m in orders)))
    for p, q in product(vectors[1:], repeat=2):
        source = lifted(orders, p, q, first=vectors[-2], second=vectors[1])
        report = metric.certify_binomial_distance(source)
        assert report["certificate"]["schema"] == metric.PRODUCT_SCHEMA
        checked = metric.check_binomial_distance(source, report["certificate"])
        assert checked["status"] == "checked" and checked["distance"] == report["distance"]
        code = source.lower()
        assert checked["n"] == code.n and checked["k"] == code.k
        assert (checked["rank_x"], checked["rank_z"]) == (code.hx.rank(), code.hz.rank())
        for sector in ("x", "z"):
            exact = css_distance(code, sector, max_weight=checked["d_"+sector])
            assert exact.status == "exact" and exact.lower_bound == checked["distance"]


def test_dependent_inactive_axes_and_noncyclic_generated_subgroups():
    cases = [
        ((2,2,2), (1,1,1), (1,1,1), 4, 2),
        ((3,3), (1,0), (0,1), 1, 3),
        ((1,5,1,7), (0,1,0,0), (0,2,0,0), 7, 3),
        ((6,4,2), (2,0,0), (0,2,0), 8, 2),
    ]
    for orders, p, q, components, d in cases:
        report = metric.certify_binomial_distance(lifted(orders, p, q))
        assert report["n"] == 2*prod(orders)
        assert report["k"] == 2*components and report["distance"] == d
        assert report["rank_x"] == report["rank_z"] == prod(orders)-components


def test_large_cartesian_torus_is_symbolic_and_verifier_is_independent(monkeypatch):
    side = (1 << 512) + 17
    source = lifted((side, side, 1), (1,0,0), (0,1,0))
    monkeypatch.setattr(LiftedProduct, "lower", forbidden)
    monkeypatch.setattr(LiftedProduct, "symbolic_checks", forbidden)
    proof = metric.certify_binomial_distance(source)["certificate"]
    assert proof["claim"]["n"] == 2*side**2 and proof["claim"]["distance"] == side
    monkeypatch.setattr(lattice, "reduced_product_basis", forbidden)
    monkeypatch.setattr(lattice, "reduced_kernel_basis", forbidden)
    monkeypatch.setattr(lattice, "_constraint_basis", forbidden)
    assert metric.check_binomial_distance(source, proof)["status"] == "checked"


def test_schemas_bind_raw_manifest_and_factor_count_and_cyclic_costs():
    cyclic = lifted((13,), (1,), (4,))
    padded = lifted((1,13), (0,1), (0,4))
    a = metric.certify_binomial_distance(cyclic)
    b = metric.certify_binomial_distance(padded)
    assert a["steps"] == 16 and metric.check_binomial_distance(cyclic, a["certificate"])["steps"] == 11
    assert a["certificate"]["schema"] == metric.SCHEMA and b["certificate"]["schema"] == metric.PRODUCT_SCHEMA
    assert a["certificate"]["claim"] == b["certificate"]["claim"] and a["source"] != b["source"]
    for source, good, wrong in ((cyclic, a["certificate"], metric.PRODUCT_SCHEMA), (padded, b["certificate"], metric.SCHEMA)):
        assert metric.check_binomial_distance(source, {**good, "schema": wrong})["status"] == "invalid_record"
    shifted = lifted((1,13), (0,1), (0,4), first=(0,1))
    assert metric.check_binomial_distance(shifted, b["certificate"])["status"] == "invalid_record"


def test_factor_and_volume_admission_precedes_hash_and_quota_counts_are_exact(monkeypatch):
    orders = (1,)*23 + (3,3)
    source = lifted(orders, (0,)*23+(1,0), (0,)*23+(0,1))
    limits = metric.BinomialLimits(max_factors=len(orders))
    full = metric.certify_binomial_distance(source, limits=limits)
    assert full["status"] == "exact"
    proof = full["certificate"]
    for method, args in ((metric.certify_binomial_distance,(source,)),(metric.check_binomial_distance,(source,proof))):
        count = method(*args, limits=limits)["steps"]
        assert method(*args, limits=replace(limits, max_steps=count))["distance"] == 3
        refusal = method(*args, limits=replace(limits, max_steps=count-1))
        assert refusal["status"] == "budget_exhausted" and refusal["steps"] == count-1 and refusal["distance"] is None
    monkeypatch.setattr(metric, "fingerprint", forbidden)
    for policy in (replace(limits, max_factors=24), replace(limits, max_steps=5*25), replace(limits, max_integer_bits=4)):
        refusal = metric.certify_binomial_distance(source, limits=policy)
        assert refusal["status"] == "budget_exhausted" and refusal["source"] is None
    huge = lifted((1 << 3000, 1 << 3000), (1,0), (0,1))
    assert metric.certify_binomial_distance(huge)["status"] == "budget_exhausted"
    cyclic = lifted((3,), (1,), (2,))
    assert metric.certify_binomial_distance(cyclic, limits=replace(limits, max_factors=0))["status"] == "budget_exhausted"
    with pytest.raises(ValueError, match="max_factors"):
        metric.BinomialLimits(max_factors=False)


def test_product_distance_supports_separate_sparse_logical_construction(monkeypatch):
    source = lifted((3,3), (1,0), (0,1))
    proof = metric.certify_binomial_distance(source)["certificate"]
    monkeypatch.setattr(LiftedProduct, "lower", forbidden)
    logical = certify_binomial_logical(source, proof, sector="z")
    assert logical["status"] == "paired"
    assert check_binomial_logical(source, logical["certificate"])["status"] == "checked"
    assert to_native_binomial_witness(source, logical["certificate"], max_axis=0)["status"] == "budget_exhausted"
