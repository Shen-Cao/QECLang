from copy import deepcopy

from qeclang.analysis.certificate_io import verify_certificate_record
from qeclang.analysis.cyclic_quotient import certify_cyclic_quotient, synthesize_cyclic_logical
from qeclang.analysis.cyclic_quotient.native import to_native_cyclic_witness
from qeclang.codes import CSSCode
from qeclang.algebra import BinaryMatrix
from qeclang.constructions.lifted import LiftedProduct
from qeclang.experiments.study import _candidate


def test_native_export_verifies_the_supplied_rows_and_packs_the_admitted_snapshot(monkeypatch):
    lift = _candidate([0, 4, 6], [0, 1, 3], 7)
    proof = certify_cyclic_quotient(lift)
    assert proof["k"] == 6
    physical = lift.lower()
    logical = synthesize_cyclic_logical(lift, proof["certificate"], sector="z", coordinates=["0x1", "0x0"])
    assert logical["status"] == "logical"
    other = CSSCode(BinaryMatrix((0,)*physical.hx.nrows, physical.n), physical.hz)
    assert to_native_cyclic_witness(lift, logical, code=other)["status"] == "invalid_record"
    raw = deepcopy(logical)

    def changed(*args, **kwargs):
        raw["operator"].clear()
        raw["dual"].clear()
        return physical

    monkeypatch.setattr(LiftedProduct, "lower", changed)
    out = to_native_cyclic_witness(lift, raw)
    assert out["status"] == "checked" and out["sparse_verification_steps"] > 0
    assert raw["operator"] == [] and verify_certificate_record(physical, out["certificate"])
