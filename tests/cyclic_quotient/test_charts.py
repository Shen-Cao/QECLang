from copy import deepcopy
from dataclasses import replace
from itertools import product

import pytest

from qeclang.analysis import cyclic_quotient as quotient
from qeclang.analysis.cyclic_quotient import chart, model, words
from qeclang.constructions import LiftedProduct
from qeclang.symbolic import GroupAlgebraElement, GroupAlgebraMatrix


def source(order, a, b):
    def matrix(word):
        element = GroupAlgebraElement.from_terms((order,), ((i,) for i in range(word.bit_length()) if word>>i & 1))
        return GroupAlgebraMatrix(((element,),),1,(order,))
    return LiftedProduct(matrix(a),matrix(b))


def forbidden(*args, **kwargs):
    raise AssertionError("unexpected expensive construction or producer operation")


def test_all_small_cyclic_codes_include_singular_seeds_and_repeated_roots():
    for order in range(1,5):
        for a,b in product(range(1<<order),repeat=2):
            lift = source(order,a,b)
            native = lift.lower()
            producer = quotient.certify_cyclic_quotient(lift)
            proof = producer["certificate"]
            checked = quotient.check_cyclic_quotient(lift,proof)
            assert producer["status"] == "certified" and checked["status"] == "checked"
            assert (checked["n"], checked["k"], checked["rank_x"], checked["rank_z"]) == (
                native.n, native.k, native.hx.rank(), native.hz.rank())
            assert producer["source"] == proof["source"] == checked["source"]
            if a == b == 0:
                for record in proof["sectors"].values():
                    assert [record[k] for k in ("h","s_prime","t_prime","alpha","beta","h_prime","F")] == [
                        "0x0","0x1","0x0","0x1","0x0","0x0","0x1"]


def test_physical_convention_has_distinct_reciprocal_sector_divisors():
    cert = quotient.certify_cyclic_quotient(source(7,0x51,0xb))["certificate"]
    assert cert["sectors"]["z"]["g"] == "0xb"
    assert cert["sectors"]["x"]["g"] == "0xd"
    assert cert["claim"] == {"n":14,"k":6,"rank_x":4,"rank_z":4}


def test_chart_reader_does_not_run_gcd_inverse_or_lowering(monkeypatch):
    lift = source(8,0b11101,0b1000101)
    cert = quotient.certify_cyclic_quotient(lift)["certificate"]
    for obj,name in ((chart,"_produce_sector"),(chart,"poly_gcd"),(words,"poly_inverse_mod"),
                     (LiftedProduct,"lower"),(LiftedProduct,"symbolic_checks")):
        monkeypatch.setattr(obj,name,forbidden)
    assert quotient.check_cyclic_quotient(lift,cert)["status"] == "checked"


def test_ordinary_products_and_bezout_normalization_reject_false_metric_equivalence():
    lift = source(2,3,3)
    cert = quotient.certify_cyclic_quotient(lift)["certificate"]
    distorted = deepcopy(cert)
    # (x+1)*x differs from (x+1)*1 by f=x^2+1, despite equality in the quotient.
    distorted["sectors"]["z"]["s_prime"] = "0x2"
    assert quotient.check_cyclic_quotient(lift,distorted)["status"] == "invalid_record"
    bad_bezout = deepcopy(cert)
    bad_bezout["sectors"]["z"].update(alpha="0x1",beta="0x0")
    assert quotient.check_cyclic_quotient(lift,bad_bezout)["status"] == "invalid_record"
    bogus = deepcopy(cert)
    # g=1 would give correct products for h and f but the cofactors would not be coprime.
    bogus["sectors"]["x"].update(g="0x1",h_prime="0x3",F="0x5",gamma="0x1",delta="0x0")
    assert quotient.check_cyclic_quotient(lift,bogus)["status"] == "invalid_record"
    bad_bezout = deepcopy(cert)
    row = bad_bezout["sectors"]["x"]
    row.update(gamma=hex(int(row["gamma"],16)^int(row["F"],16)),delta=hex(int(row["delta"],16)^int(row["h_prime"],16)))
    assert quotient.check_cyclic_quotient(lift,bad_bezout)["status"] == "invalid_record"
    zero = source(4,0,0)
    bad = quotient.certify_cyclic_quotient(zero)["certificate"]
    bad["sectors"]["x"].update(s_prime="0x0",t_prime="0x1",alpha="0x0",beta="0x1")
    assert quotient.check_cyclic_quotient(zero,bad)["status"] == "invalid_record"


@pytest.mark.parametrize("mutation", [
    lambda c: c.update(order=True), lambda c: c.update(schema="x"), lambda c: c["claim"].update(k=True),
    lambda c: c["sectors"]["z"].update(t="0x00"), lambda c: c["sectors"]["x"].update(F="0X1"),
    lambda c: c["sectors"]["x"].update(g="0xA"), lambda c: c["sectors"]["z"].update(extra="0x0"),
    lambda c: c["sectors"]["x"].update(gamma=5), lambda c: c.update(source="0"*64),
])
def test_wire_rejects_forged_or_noncanonical_fields(mutation):
    lift = source(7,3,9)
    cert = quotient.certify_cyclic_quotient(lift)["certificate"]
    mutation(cert)
    result = quotient.check_cyclic_quotient(lift,cert)
    assert result["status"] == "invalid_record" and result["k"] is None


def test_source_and_arithmetic_caps_are_preflighted(monkeypatch):
    lift = source(7,3,9)
    p = quotient.certify_cyclic_quotient(lift)
    cert, limits = p["certificate"], quotient.CyclicQuotientLimits()
    for method,args in ((quotient.certify_cyclic_quotient,(lift,)),(quotient.check_cyclic_quotient,(lift,cert))):
        baseline = method(*args)
        assert method(*args,limits=replace(limits,max_steps=baseline["steps"])) == {
            **baseline, "limits":{**baseline["limits"],"max_steps":baseline["steps"]}}
        small = method(*args,limits=replace(limits,max_steps=baseline["steps"]-1))
        assert small["status"] == "budget_exhausted" and small["k"] is None
    bad = deepcopy(cert)
    bad["sectors"]["x"]["s_prime"] = "0x" + "f"*2000
    assert quotient.check_cyclic_quotient(lift,bad)["status"] == "budget_exhausted"
    monkeypatch.setattr(model,"fingerprint",forbidden)
    for policy in (replace(limits,max_order=6),replace(limits,max_steps=2),replace(limits,max_terms=3)):
        assert quotient.certify_cyclic_quotient(lift,limits=policy)["status"] == "budget_exhausted"
    huge = source(1<<100_000,3,9)
    assert quotient.certify_cyclic_quotient(huge)["status"] == "budget_exhausted"
    elem = GroupAlgebraElement.from_terms((3,3),[(0,0)])
    poly = GroupAlgebraMatrix(((elem,),),1,(3,3))
    assert quotient.certify_cyclic_quotient(LiftedProduct(poly,poly))["status"] == "unsupported"
    one = GroupAlgebraElement.from_terms((7,),[(0,)])
    matrix = GroupAlgebraMatrix(((one,one),),2,(7,))
    assert quotient.certify_cyclic_quotient(LiftedProduct(matrix,matrix))["status"] == "unsupported"
