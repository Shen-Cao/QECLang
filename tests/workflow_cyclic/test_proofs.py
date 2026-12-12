from collections import Counter
from copy import deepcopy

import pytest

from qeclang.algebra.polynomial import WorkLimitExceeded
from qeclang.analysis.cyclic_quotient import (
    certify_cyclic_quotient, chart, synthesize_cyclic_logical,
)
from qeclang.analysis.cyclic_quotient.distance import CyclicDistanceLimits, certify_cyclic_distance
from qeclang.analysis.cyclic_quotient.distance.check import check_cyclic_distance
from qeclang.analysis.cyclic_quotient.distance.materialize import materialize_cyclic_distance_witness
from qeclang.analysis.cyclic_quotient.low_weight import certify_cyclic_low_weight, producer
from qeclang.analysis.cyclic_quotient.trellis import forward
from qeclang.constructions import LiftedProduct
from qeclang.experiments.study import _candidate
from qeclang.workflow import ExecutionLimits, InspectionLimits
from qeclang.workflow.cyclic.proofs import verify_import
from qeclang.workflow.import_artifact import ImportLimits


class Reader:
    def __init__(self, limits=ExecutionLimits(), **caps):
        self.limits = limits
        self.caps = caps
        self.spent = Counter()

    def remaining(self, name):
        return self.caps.get(name, 1_000_000) - self.spent[name]

    def charge(self, name, count):
        assert 0 <= count <= self.remaining(name)
        self.spent[name] += count

    def read(self, kind, lift, certificate, receipt=None):
        record = None if receipt is None else {k: v for k, v in receipt.items() if k != "chart_certificate"}
        return verify_import("lift.import_cyclic_" + kind, lift, certificate, record,
                             self.limits, self.remaining, self.charge)


@pytest.fixture
def cyclic():
    lift = _candidate([0, 4, 5], [0, 1, 3, 4], 6)
    return lift, certify_cyclic_quotient(lift)["certificate"]


def test_detached_chart_and_both_logical_witness_formats(cyclic, monkeypatch):
    lift, cert = cyclic
    canonical = synthesize_cyclic_logical(lift, cert, sector="z", coordinates=["0x1", "0x0"])
    orbit = certify_cyclic_distance(lift, cert)
    translated = materialize_cyclic_distance_witness(lift, orbit)
    exclusion = certify_cyclic_low_weight(lift, cert)
    assert translated["boundary_multiplier"] != "0x0"
    assert canonical["dual_weight"] < canonical["weight"]

    def forbid(*args, **kwargs):
        pytest.fail("proof import used construction, forward search or binary expansion")

    monkeypatch.setattr(LiftedProduct, "lower", forbid)
    monkeypatch.setattr(chart, "_produce_sector", forbid)
    monkeypatch.setattr(producer, "representatives", forbid)
    monkeypatch.setattr(forward, "solve", forbid)
    reader = Reader(cyclic_algebra_steps=2**70)
    actual = reader.read("chart", lift, cert)
    assert actual == cert and actual["sectors"]["z"] is not cert["sectors"]["z"]
    assert reader.read("logical", lift, cert, canonical) == (1, canonical["dual_weight"])
    assert reader.read("logical", lift, cert, translated) == (1, 2)
    for kind, receipt in (("distance", orbit), ("low_weight", exclusion)):
        assert reader.read(kind, lift, cert, receipt) == (2, 2)


def test_unresolved_claims_and_no_logicals_remain_distinct(cyclic):
    lift, cert = cyclic
    partial = certify_cyclic_distance(lift, cert, limits=CyclicDistanceLimits(max_candidates=0))
    assert Reader().read("distance", lift, cert, partial) == (1, 3)
    upper = certify_cyclic_low_weight(lift, cert, through=1)
    assert Reader().read("low_weight", lift, cert, upper) == (2, 3)
    lift = _candidate([0], [1, 2], 3)
    cert = certify_cyclic_quotient(lift)["certificate"]
    for kind, method in (("low_weight", certify_cyclic_low_weight), ("distance", certify_cyclic_distance)):
        assert Reader().read(kind, lift, cert, method(lift, cert)) == (None, None)


def test_exact_reader_costs_and_partial_orbit_refusal(cyclic):
    lift, cert = cyclic
    receipt = certify_cyclic_distance(lift, cert)
    cost = check_cyclic_distance(lift, receipt)["usage"]
    caps = {"cyclic_" + key: cost[key] for key in
            ("orbit_steps", "algebra_steps", "transitions", "state_visits")}
    reader = Reader(InspectionLimits(), **caps)
    assert reader.read("distance", lift, cert, receipt) == (2, 2)
    assert reader.spent == caps
    for name in caps:
        limited = Reader(**{name: caps[name] - 1})
        with pytest.raises(WorkLimitExceeded):
            limited.read("distance", lift, cert, receipt)
        assert limited.spent["cyclic_algebra_steps"] > 0
        assert 0 < limited.spent[name] < caps[name]


def test_shared_chart_steps_and_late_structural_refusal(cyclic):
    lift, cert = cyclic
    receipt = certify_cyclic_low_weight(lift, cert)
    cost = receipt["chart_steps"]
    shared = Reader(cyclic_algebra_steps=2 * cost - 1)
    shared.read("chart", lift, cert)
    with pytest.raises(WorkLimitExceeded):
        shared.read("low_weight", lift, cert, receipt)
    assert cost < shared.spent["cyclic_algebra_steps"] < 2 * cost
    short = Reader(exclusion_verify_steps=8)
    with pytest.raises(WorkLimitExceeded):
        short.read("low_weight", lift, cert, receipt)
    assert short.spent == {"cyclic_algebra_steps": cost, "exclusion_verify_steps": 8}


def test_shape_and_artifact_admission_caps(cyclic):
    lift, cert = cyclic
    for limits in (ExecutionLimits(max_lift_degree=5), ExecutionLimits(max_symbolic_terms=6),
                   InspectionLimits(artifacts=ImportLimits(max_lift_terms=6))):
        with pytest.raises(WorkLimitExceeded):
            Reader(limits).read("chart", lift, cert)
    logical = synthesize_cyclic_logical(lift, cert, sector="x", coordinates=["0x1", "0x0"])
    for limits in (ExecutionLimits(max_exclusion_indices=0),
                   InspectionLimits(artifacts=ImportLimits(max_low_weight_indices=0))):
        for kind, row in (("logical", logical), ("low_weight", certify_cyclic_low_weight(lift, cert))):
            reader = Reader(limits)
            with pytest.raises(WorkLimitExceeded):
                reader.read(kind, lift, cert, row)
            assert reader.spent["cyclic_algebra_steps"] > 0


def test_reject_extra_chart_zero_class_and_corrupt_proofs(cyclic):
    lift, cert = cyclic
    evidence = certify_cyclic_low_weight(lift, cert)
    reader = Reader()
    with pytest.raises(ValueError):
        verify_import("lift.import_cyclic_low_weight", lift, cert, evidence, reader.limits,
                      reader.remaining, reader.charge)
    assert not reader.spent
    zero = synthesize_cyclic_logical(lift, cert, sector="z", coordinates=["0x0", "0x0"])
    with pytest.raises(ValueError):
        reader.read("logical", lift, cert, zero)
    assert reader.spent["cyclic_algebra_steps"] > 0
    evidence["proof"]["witness"]["coordinates"] = ["0x0", "0x0"]
    with pytest.raises(ValueError):
        reader.read("low_weight", lift, cert, evidence)
    assert reader.spent["exclusion_verify_steps"] > 0
    bad = deepcopy(cert)
    bad["sectors"]["z"]["h"] = "0x0"
    prior = reader.spent["cyclic_algebra_steps"]
    with pytest.raises(ValueError):
        reader.read("chart", lift, bad)
    assert reader.spent["cyclic_algebra_steps"] > prior
