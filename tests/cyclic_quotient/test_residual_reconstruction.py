from collections import Counter
from copy import deepcopy
from dataclasses import replace

import pytest

from qeclang.algebra import BinaryMatrix
from qeclang.algebra.binary import set_bits
from qeclang.analysis.cyclic_quotient import (
    CyclicQuotientLimits, certify_cyclic_quotient, logical, residual)
from qeclang.analysis.cyclic_quotient.logical_check import check_cyclic_logical
from qeclang.constructions import LiftedProduct
from qeclang.experiments.study import _candidate


def pauli(x=0, z=0):
    return {"schema": "qeclang.sparse_pauli.v1", "x": list(set_bits(x)), "z": list(set_bits(z))}


def iff_no_claim(report, status):
    assert report["status"] == status, report
    for key in ("source", "weight", "classification", "coordinates", "stabilizer_multipliers", "syndrome"):
        assert report[key] is None


@pytest.mark.parametrize("a,b,order", [
    ((), (), 2), ((0,), (), 3), ((), (0, 2), 3), ((0, 1, 2), (0, 1, 2), 3), ((0, 1), (1, 2), 4)])
def test_direct_row_space_fibers_match_closed_quotient_coordinates(a, b, order):
    lift = _candidate(a, b, order)
    code = lift.lower()
    chart = certify_cyclic_quotient(lift)["certificate"]
    for sector in ("x", "z"):
        same, opposite = (code.hx, code.hz) if sector == "x" else (code.hz, code.hx)
        counts = Counter()
        for w in range(1 << code.n):
            arg = pauli(**{sector: w})
            classified = residual.classify_cyclic_residual(lift, chart, arg)
            checked = residual.check_cyclic_residual(lift, classified)
            assert checked["status"] == "checked", checked
            assert checked["weight"] == w.bit_count()
            opposite_syndrome = opposite.matvec(w)
            checks = "z_checks" if sector == "x" else "x_checks"
            assert checked["syndrome"][checks] == list(set_bits(opposite_syndrome))
            if opposite_syndrome:
                assert checked["classification"] == "detectable" and checked["coordinates"] is None
                continue
            pair = checked["coordinates"][sector]
            counts[tuple(pair)] += 1
            assert (pair == ["0x0", "0x0"]) == same.contains(w)
            canonical = logical.synthesize_cyclic_logical(lift, chart, sector=sector, coordinates=pair)
            representative = sum(1 << j for j in canonical["operator"])
            rho = int(checked["stabilizer_multipliers"][sector], 16)
            for j in set_bits(rho):
                representative ^= same.rows[j]
            assert w == representative
        assert len(counts) == 1 << code.k and set(counts.values()) == {1 << same.rank()}


def test_original_offsets_zero_maps_y_weight_and_joint_corrections():
    lift = _candidate((1, 2), (0, 3), 5)
    cert = certify_cyclic_quotient(lift)["certificate"]
    code = lift.lower()
    error, corr = pauli(1 << 7, (1 << 7) | 1), pauli(1, 1)
    checked = residual.classify_cyclic_residual(lift, cert, error, correction=corr)
    assert checked["weight"] == 2 and checked["classification"] == "detectable"
    assert checked["syndrome"] == {"x_checks": list(set_bits(code.hx.matvec(1 << 7))),
                                   "z_checks": list(set_bits(code.hz.matvec(1 | 1 << 7)))}
    assert residual.check_cyclic_residual(lift, checked)["status"] == "checked"
    error["x"].clear()
    assert checked["error"]["x"] == [7]
    zero = _candidate((), (), 4)
    cert = certify_cyclic_quotient(zero)["certificate"]
    r = residual.classify_cyclic_residual(zero, cert, pauli(3 | (1 << 5), 1 << 7))
    assert r["coordinates"] == {"x": ["0x3", "0x2"], "z": ["0x0", "0x8"]}
    assert r["stabilizer_multipliers"] == {"x": "0x0", "z": "0x0"}
    assert residual.check_cyclic_residual(zero, r)["classification"] == "logical"


def test_closed_witness_verifier_uses_no_extraction_and_rejects_forged_equations(monkeypatch):
    lift = _candidate((0, 1, 2, 3), (1, 3, 5, 7), 8)
    chart = certify_cyclic_quotient(lift)["certificate"]
    code = lift.lower()
    synthesis = logical.synthesize_cyclic_logical(lift, chart, sector="x", coordinates=["0x5", "0x3"])
    word = sum(1 << i for i in synthesis["operator"]) ^ code.hx.rows[1]
    row = residual.classify_cyclic_residual(lift, chart, pauli(word))
    assert row["coordinates"]["x"] == ["0x5", "0x3"] and row["stabilizer_multipliers"]["x"] == "0x2"

    def trap(*args, **kwargs):
        pytest.fail("reader invoked a producer, solver or physical lowering")

    monkeypatch.setattr(residual, "_extract", trap)
    monkeypatch.setattr(logical, "representative", trap)
    monkeypatch.setattr(logical, "dual_for_nonzero", trap)
    monkeypatch.setattr(LiftedProduct, "lower", trap)
    for method in ("row_basis", "rank", "solve"):
        monkeypatch.setattr(BinaryMatrix, method, trap)
    assert residual.check_cyclic_residual(lift, row)["status"] == "checked"
    assert check_cyclic_logical(lift, synthesis)["status"] == "checked"
    variants = [dict(row, source="0"*64), dict(row, weight=True), dict(row, classification="stabilizer"),
                dict(row, coordinates={**row["coordinates"], "x": ["0x4", "0x3"]}),
                dict(row, coordinates={**row["coordinates"], "x": ["0x05", "0x3"]}),
                dict(row, coordinates={**row["coordinates"], "x": ["0x5", hex(int("3", 16)^int(chart["sectors"]["x"]["g"], 16))]}),
                dict(row, stabilizer_multipliers={"x": "0x0", "z": "0x0"})]
    # Adding F to rho has no physical effect, but violates the canonical degree.
    alt = hex(2 ^ int(chart["sectors"]["x"]["F"], 16))
    variants.append(dict(row, stabilizer_multipliers={"x": alt, "z": "0x0"}))
    for bad in variants:
        iff_no_claim(residual.check_cyclic_residual(lift, bad), "invalid_record")


def test_budgets_and_refusal_accounting_for_input_syndrome_and_step_cutoffs(monkeypatch):
    lift = _candidate((1, 2), (0, 3), 5)
    cert = certify_cyclic_quotient(lift)["certificate"]
    err = pauli(1, 1)
    out = residual.classify_cyclic_residual(lift, cert, err)
    size = sum(map(len, out["syndrome"].values()))
    both = CyclicQuotientLimits(max_order=5, max_terms=4, max_input_sites=2, max_output_sites=size)
    for method, args in ((residual.classify_cyclic_residual, (lift, cert, err)),
                         (residual.check_cyclic_residual, (lift, out))):
        ok = method(*args, limits=both)
        assert ok["status"] == "checked"
        assert method(*args, limits=replace(both, max_steps=ok["steps"]))["status"] == "checked"
        for key, bound in (("max_steps", ok["steps"]-1), ("max_input_sites", 1), ("max_output_sites", size-1),
                           ("max_order", 4), ("max_terms", 3)):
            iff_no_claim(method(*args, limits=replace(both, **{key: bound})), "budget_exhausted")
    stopped = residual.classify_cyclic_residual(lift, cert, err, limits=replace(both, max_order=0))
    assert residual.check_cyclic_residual(lift, stopped)["status"] == "no_evidence"
    assert residual.check_cyclic_residual(lift, dict(stopped, syndrome=out["syndrome"]))["status"] == "invalid_record"
    for ex in ([1 << 5000], [True], [0, 0], [10], [-1], [2, 1]):
        iff_no_claim(residual.classify_cyclic_residual(lift, cert, dict(err, x=ex)), "invalid_record")
    huge = _candidate((0, 1), (0,), 1 << 2048)
    monkeypatch.setattr(LiftedProduct, "lower", lambda *a, **kw: pytest.fail("physical allocation"))
    iff_no_claim(residual.classify_cyclic_residual(huge, cert, err), "budget_exhausted")


def test_wrong_source_open_claims_and_rehashed_chart_are_rejected():
    lift = _candidate((0, 1, 2), (0, 1, 2), 5)
    chart = certify_cyclic_quotient(lift)["certificate"]
    row = residual.classify_cyclic_residual(lift, chart, pauli(1))
    assert row["classification"] == "detectable"
    other = _candidate((1, 2, 3), (0, 1, 2), 5)
    bads = [(other, row), (lift, dict(row, coordinates={"x": ["0x0", "0x0"], "z": ["0x0", "0x0"]})),
            (lift, dict(row, syndrome={"x_checks": row["syndrome"]["z_checks"], "z_checks": []}))]
    rebound = deepcopy(row)
    other_cert = certify_cyclic_quotient(other)["certificate"]
    rebound["chart_certificate"]["source"] = rebound["source"] = other_cert["source"]
    bads.append((other, rebound))
    for subject, altered in bads:
        iff_no_claim(residual.check_cyclic_residual(subject, altered), "invalid_record")
