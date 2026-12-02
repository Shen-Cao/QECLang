from dataclasses import replace

from qeclang.algebra.binary import set_bits
from qeclang.analysis.cyclic_quotient import CyclicQuotientLimits, certify_cyclic_quotient
from qeclang.analysis.cyclic_quotient.logical import synthesize_cyclic_logical
from qeclang.analysis.cyclic_quotient.logical_check import check_cyclic_logical
from qeclang.experiments.study import _candidate


def test_zero_class_and_nonzero_optional_dual_representative():
    lift = _candidate((0, 1), (1, 2), 4)
    chart = certify_cyclic_quotient(lift)["certificate"]
    code = lift.lower()
    for sector, opposite in (("x", code.hz), ("z", code.hx)):
        zero = synthesize_cyclic_logical(lift, chart, sector=sector, coordinates=["0x0", "0x0"])
        checked = check_cyclic_logical(lift, zero)
        assert checked["kind"] == "zero_class" and checked["weight"] == 0 and checked["dual_weight"] is None
        for change in ({"dual": [], "dual_weight": 0}, {"weight": False}, {"operator": [0], "weight": 1}):
            assert check_cyclic_logical(lift, dict(zero, **change))["status"] == "invalid_record"
        for coordinates in (["0x1", "0x0"], ["0x0", "0x1"], ["0x1", "0x1"]):
            record = synthesize_cyclic_logical(lift, chart, sector=sector, coordinates=coordinates)
            assert check_cyclic_logical(lift, record)["coordinates"] == coordinates
            # The dual can be shifted by an opposite-sector stabilizer without affecting odd pairing.
            alternate = list(set_bits(sum(1 << j for j in record["dual"]) ^ opposite.rows[0]))
            changed = dict(record, dual=alternate, dual_weight=len(alternate))
            assert check_cyclic_logical(lift, changed)["status"] == "checked"
            same = code.hx if sector == "x" else code.hz
            translated = list(set_bits(sum(1 << j for j in record["operator"]) ^ same.rows[0]))
            assert check_cyclic_logical(lift, dict(record, operator=translated, weight=len(translated)))["status"] == "invalid_record"


def test_physical_pair_tampering_refuses_without_partial_claim():
    lift = _candidate((0, 1, 2, 3), (1, 3, 5, 7), 8)
    chart = certify_cyclic_quotient(lift)["certificate"]
    row = synthesize_cyclic_logical(lift, chart, sector="z", coordinates=["0x3", "0x5"])
    bads = [dict(row, dual=[], dual_weight=0), dict(row, operator=[0, 0], weight=2),
            dict(row, dual=[False, *row["dual"][1:]]), dict(row, coordinates=["0x4", "0x5"]),
            dict(row, coordinates=[True, "0x5"]), dict(row, dual_weight=row["dual_weight"]+1),
            dict(row, source="0"*64), dict(row, status="zero_class")]
    for bad in bads:
        report = check_cyclic_logical(lift, bad)
        assert report["status"] == "invalid_record" and report["kind"] is None
        assert report["weight"] is None and report["coordinates"] is None and report["source"] is None
    full = check_cyclic_logical(lift, row)
    assert full["status"] == "checked"
    size = row["weight"]+row["dual_weight"]
    exact = CyclicQuotientLimits(max_input_sites=size, max_steps=full["steps"])
    assert check_cyclic_logical(lift, row, limits=exact)["status"] == "checked"
    for key, cap in (("max_input_sites", size-1), ("max_steps", full["steps"]-1)):
        assert check_cyclic_logical(lift, row, limits=replace(exact, **{key: cap}))["status"] == "budget_exhausted"
    unavailable = synthesize_cyclic_logical(lift, chart, sector="z", coordinates=["0x3", "0x5"],
                                             limits=replace(exact, max_output_sites=0, max_steps=1_000_000))
    assert unavailable["status"] == "budget_exhausted"
    assert check_cyclic_logical(lift, unavailable)["status"] == "no_evidence"
    assert check_cyclic_logical(lift, dict(unavailable, weight=0))["status"] == "invalid_record"
