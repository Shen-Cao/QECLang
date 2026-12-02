from dataclasses import replace
from itertools import product

from qeclang.analysis.certificates import LogicalWitness, verify_css_logical
from qeclang.analysis.cyclic_quotient import CyclicQuotientLimits, certify_cyclic_quotient, synthesize_cyclic_logical
from qeclang.constructions import LiftedProduct
from qeclang.experiments.study import _candidate


def word(sites):
    return sum(1<<i for i in sites)


def test_synthesis_enumerates_distinct_logical_cosets_in_both_sectors():
    for L in range(1,5):
        for A,B in product(range(1<<L),repeat=2):
            a,b = ([i for i in range(L) if w>>i&1] for w in (A,B))
            lift = _candidate(a,b,L)
            code = lift.lower()
            cert = certify_cyclic_quotient(lift)["certificate"]
            for sector,opposite,same in (("x",code.hz,code.hx),("z",code.hx,code.hz)):
                rowspace = {0}
                for row in same.rows:
                    rowspace |= {w^row for w in rowspace}
                cosets = set()
                for x,y in product(range(1<<(code.k//2)), repeat=2):
                    result = synthesize_cyclic_logical(lift,cert,sector=sector,coordinates=[hex(x),hex(y)])
                    op = word(result["operator"])
                    assert not opposite.matvec(op) and result["weight"] == op.bit_count()
                    assert not result["operator"] or result["operator"] == sorted(set(result["operator"]))
                    cosets.add(min(op^r for r in rowspace))
                    if x or y:
                        assert result["status"] == "logical" and result["dual_weight"] == len(result["dual"])
                        witness = LogicalWitness(sector,op,word(result["dual"]),result["weight"])
                        assert verify_css_logical(code,witness)
                    else:
                        assert result["status"] == "zero_class" and result["dual"] is result["dual_weight"] is None
                assert len(cosets) == 1<<code.k


def test_logical_synthesis_caps_both_supports_and_keeps_certificate_detached():
    lift = _candidate([0,2],[1,3],4)
    cert = certify_cyclic_quotient(lift)["certificate"]
    limits = CyclicQuotientLimits()
    def synth(c, policy=limits):
        return synthesize_cyclic_logical(lift,cert,sector="z",coordinates=c,limits=policy)
    full = synth(["0x1","0x2"])
    assert full["status"] == "logical"
    total = full["weight"] + full["dual_weight"]
    assert synth(full["coordinates"],replace(limits,max_output_sites=total))["operator"] == full["operator"]
    for policy in (replace(limits,max_output_sites=total-1),replace(limits,max_steps=full["steps"]-1)):
        small = synth(full["coordinates"],policy)
        assert small["status"] == "budget_exhausted" and small["operator"] is small["dual"] is small["chart_certificate"] is None
    zero = synth(["0x0","0x0"],replace(limits,max_output_sites=0))
    assert zero["status"] == "zero_class" and zero["operator"] == []
    for bad in (["0x4","0x0"], ["0x00","0x0"], {"a":"0x1","b":"0x0"}, [3,1]):
        assert synth(bad)["status"] == "invalid_record"
    full["chart_certificate"]["sectors"]["x"]["g"] = "stale"
    cert["sectors"]["x"]["F"] = "changed"
    assert full["chart_certificate"]["sectors"]["x"]["F"] != "changed" and cert["sectors"]["x"]["g"] != "stale"


def test_poly_factor_does_not_assume_square_free_modulus():
    lift = _candidate([0,2],[0,2],4)
    cert = certify_cyclic_quotient(lift)["certificate"]
    for sector in ("x","z"):
        row = cert["sectors"][sector]
        assert row["g"] == row["F"] == "0x5"
        for coords in (["0x0","0x3"], ["0x3","0x0"], ["0x3","0x3"]):
            r = synthesize_cyclic_logical(lift,cert,sector=sector,coordinates=coords)
            assert r["status"] == "logical" and (word(r["dual"]) & word(r["operator"])).bit_count() % 2


def test_large_repeated_root_keeps_synthesis_in_cyclic_polynomials(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("unexpected check lowering during cyclic synthesis")
    monkeypatch.setattr(LiftedProduct, "lower", forbidden)
    monkeypatch.setattr(LiftedProduct, "symbolic_checks", forbidden)
    order = 4096
    lift = _candidate([0,order//2], [0,order//2], order)
    result = certify_cyclic_quotient(lift)
    assert result["status"] == "certified" and result["k"] == order
    synth = synthesize_cyclic_logical(lift,result["certificate"],sector="z",coordinates=["0x1","0x0"],
                                     limits=CyclicQuotientLimits(max_output_sites=4))
    assert synth["status"] == "logical" and synth["weight"] == synth["dual_weight"] == 2
