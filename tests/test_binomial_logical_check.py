from copy import deepcopy
from dataclasses import replace
from itertools import combinations
import json

import pytest

from qeclang.algebra import BinaryMatrix
from qeclang.algebra.binary import set_bits
from qeclang.analysis import binomial_logical_check as checker
from qeclang.analysis import binomial_logicals as producer
from qeclang.analysis.binomial_distance import certify_binomial_distance
from qeclang.analysis.binomial_winding import support_class
from qeclang.analysis.certificate_io import presentation_fingerprint, verify_certificate_record
from qeclang.codes import CSSCode
from qeclang.constructions import LiftedProduct
from qeclang.constructions.records import fingerprint
from qeclang.experiments.study import _candidate


Limits = producer.BinomialLogicalLimits


def certificate(lift, sector="z", *, component=0, limits=Limits()):
    distance = certify_binomial_distance(lift)["certificate"]
    return producer.certify_binomial_logical(lift, distance, sector=sector,
                                             component=component, limits=limits)["certificate"]


def no_facts(report):
    assert report["status"] != "checked"
    for key in ("weight", "distance", "conjugate_weight", "evidence", "operator_class", "dual_class"):
        assert report[key] is None


def translate(sites, steps, length):
    return sorted((site//length)*length + (site%length+steps) % length for site in sites)


@pytest.mark.parametrize("sector", ["x", "z"])
def test_accepts_noncanonical_routes_by_physical_evidence_and_native_roundtrip(sector, monkeypatch):
    lift = _candidate((1, 3), (0, 4), 14)
    code = lift.lower()
    cert = certificate(lift, sector, component=1)
    original = cert["operator"]
    cert["operator"] = translate(original, 2, 14)
    assert cert["operator"] != original
    cert["winding"] = [-v for v in cert["winding"]]

    def trap(*_args, **_kwargs):
        pytest.fail("independent reader invoked a path/rank producer")

    monkeypatch.setattr(producer, "_walk", trap)
    monkeypatch.setattr(LiftedProduct, "lower", trap)
    for method in ("rank", "solve", "row_basis"):
        monkeypatch.setattr(BinaryMatrix, method, trap)
    report = checker.check_binomial_logical(lift, cert)
    assert report["status"] == "checked" and report["evidence"] == "paired"
    assert report["component"] == 1 and any(report["operator_class"]) and any(report["dual_class"])
    assert report["path_steps"] == report["support_indices"] == len(cert["operator"])+len(cert["dual"])
    native = checker.to_native_binomial_witness(lift, cert, code=code)
    assert native["status"] == "checked" and native["source"] == fingerprint(lift)
    record = native["certificate"]
    assert native["presentation"] == record["source"] == presentation_fingerprint(code)
    assert record["claim"] == {"sector": sector, "distance_upper_bound": cert["distance"]}
    assert verify_certificate_record(code, json.loads(json.dumps(record)))


def test_even_syndrome_stabilizer_and_competing_nonzero_class_do_not_certify():
    # A complete face has the same weight as a shortest logical, with a zero winding class.
    lift = _candidate((0, 1), (0, 4), 13)
    record = certificate(lift)
    face = list(set_bits(lift.lower().hz.rows[0]))
    assert len(face) == record["distance"] == 4
    weak = dict(record, operator=face, dual=None)
    result = checker.check_binomial_logical(lift, weak)
    assert "winding class" in result["reason"]
    no_facts(result)

    # Four distinct parallel edges give three nonzero mod-two homology classes.
    lift = _candidate((0, 1), (0, 1), 2)
    cert = certificate(lift)
    accepted = invalid = 0
    for sites in combinations(range(4), 2):
        result = checker.check_binomial_logical(lift, dict(cert, operator=list(sites), dual=None))
        if result["status"] == "checked":
            accepted += 1
        else:
            assert "winding class" in result["reason"]
            invalid += 1
    assert (accepted, invalid) == (2, 4)


def test_disconnected_walks_add_their_homology_classes_mod_two():
    lift = _candidate((0, 1), (0, 1), 4)
    basis = certify_binomial_distance(lift)["certificate"]["basis"]
    options = dict(sector="z", order=4, a=(0, 1), b=(0, 1), component=0, components=1,
                   basis=basis, integer_bits=8)
    assert support_class([1, 4], **options) != (0, 0)
    assert support_class([1, 4], **options) == support_class([3, 6], **options)
    assert support_class([1, 3, 4, 6], **options) == (0, 0)


def test_rejects_corrupt_metadata_incidences_components_and_dual():
    lift = _candidate((1, 3), (0, 4), 14)
    old = certificate(lift, "x", component=1)
    cases = [dict(old, component=0), dict(old, component=True), dict(old, sector="y"),
             dict(old, source="0"*64), dict(old, distance=old["distance"]+1),
             dict(old, winding=[0, 0]), dict(old, conjugate_winding=old["winding"]),
             dict(old, dual=old["dual"][:-1]), dict(old, operator=old["operator"][::-1]),
             dict(old, operator=[True, *old["operator"][1:]]),
             dict(old, operator=[old["operator"][1], *old["operator"][1:]]),
             dict(old, operator=translate(old["operator"], 1, 14)),
             dict(old, dual=translate(old["dual"], 1, 14)), dict(old, stray=True)]
    wrong = deepcopy(old)
    wrong["distance_certificate"]["basis"][0] = [0, 0]
    cases.append(wrong)
    for data in cases:
        result = checker.check_binomial_logical(lift, data)
        assert result["status"] == "invalid_record"
        no_facts(result)
    # An odd determinant alone does not certify minimum conjugate weight.
    skew = _candidate((0, 1), (0, 100), 102)
    one = certificate(skew)
    assert one["conjugate_weight"] == 51
    t = one["conjugate_winding"]
    w = one["winding"]
    longer = [x+100*y for x, y in zip(t, w)]
    bad = dict(one, conjugate_winding=longer, conjugate_weight=sum(map(abs, longer)), dual=None)
    assert "minimum" in checker.check_binomial_logical(skew, bad)["reason"]


def test_exact_reader_budgets_and_very_large_unpacked_components(monkeypatch):
    def trap(*args, **kwargs):
        pytest.fail("attempted a physical expansion for a sparse proof")

    monkeypatch.setattr(LiftedProduct, "lower", trap)
    g = 1 << 1024
    huge = _candidate((0, g), (0, g), 2*g)
    record = certificate(huge, "x", component=g-1)
    checked = checker.check_binomial_logical(huge, record)
    assert checked["status"] == "checked" and checked["support_indices"] == checked["path_steps"] == 4
    for key, required in (("max_support_indices", 4), ("max_path_steps", 4), ("max_steps", checked["steps"])):
        assert checker.check_binomial_logical(huge, record, limits=replace(Limits(), **{key: required}))["status"] == "checked"
        refused = checker.check_binomial_logical(huge, record, limits=replace(Limits(), **{key: required-1}))
        assert refused["status"] == "budget_exhausted"
        no_facts(refused)
    overflow = dict(record, operator=[1 << 4096, record["operator"][1]])
    assert checker.check_binomial_logical(huge, overflow)["status"] == "budget_exhausted"
    native = checker.to_native_binomial_witness(huge, record)
    assert native["status"] == "budget_exhausted" and native["certificate"] is None
    # The optimal partner can be astronomically longer than the primary.
    odd = _candidate((0, 1), (0, 1), g+1)
    cap = Limits(max_support_indices=2, max_path_steps=2)
    partial = certificate(odd, limits=cap)
    checked = checker.check_binomial_logical(odd, partial, limits=cap)
    assert checked["status"] == "checked" and checked["evidence"] == "operator_only"
    assert checked["conjugate_weight"] == g+1 and checked["dual_class"] is None and checked["dual_weight"] is None
    native = checker.to_native_binomial_witness(odd, partial, limits=cap)
    assert native["status"] == "operator_only" and native["certificate"] is None


def test_native_bridge_preflights_actual_rows_words_and_ordering(monkeypatch):
    lift = _candidate((0, 1), (0, 3), 7)
    code = lift.lower()
    record = certificate(lift)
    full = checker.to_native_binomial_witness(lift, record)
    assert full["status"] == "checked"
    reordered = CSSCode(BinaryMatrix(code.hx.rows[::-1], code.n), code.hz)
    mismatch = checker.to_native_binomial_witness(lift, record, code=reordered)
    assert mismatch["status"] == "invalid_record" and mismatch["certificate"] is None
    monkeypatch.setattr(LiftedProduct, "lower", lambda *args, **kwargs: pytest.fail("budget guard was late"))
    for key, amount in (("max_axis", 14), ("max_matrix_bits", 245), ("max_word_bits", 28),
                        ("max_lift_comparison_units", full["comparison_units"])):
        ok = checker.to_native_binomial_witness(lift, record, code=code, **{key: amount})
        assert ok["certificate"] == full["certificate"]
        denied = checker.to_native_binomial_witness(lift, record, **{key: amount-1})
        assert denied["status"] == "budget_exhausted" and denied["certificate"] is None and key in denied["reason"]
