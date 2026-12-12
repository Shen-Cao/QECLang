"""Realization on the original columns, including repeated-root stabilizer collisions."""
from dataclasses import replace

import pytest

from qeclang.analysis.cyclic_quotient import CyclicQuotientLimits, certify_cyclic_quotient, chart
from qeclang.analysis.cyclic_quotient.logical import TRANSLATE_SCHEMA
from qeclang.analysis.cyclic_quotient.logical_check import check_cyclic_logical
from qeclang.analysis.cyclic_quotient.native import to_native_cyclic_witness
from qeclang.analysis.divisor_bound import producer
from qeclang.analysis.divisor_bound.check import check_divisor_bound
from qeclang.analysis.divisor_bound.materialize import materialize_divisor_bound
from qeclang.constructions import LiftedProduct
from qeclang.constructions.cyclic_domain import CyclicDivisorSpec
from qeclang.experiments.study import _candidate
from qeclang.workflow import ExecutionLimits, Program, execute, inspect_run
from qeclang.workflow.cyclic.builder import cyclic_program


def _instance(a, b, order=4, divisor=3, anchored=True):
    spec = CyclicDivisorSpec(order, divisor, len(a), len(b), anchored)
    lift = _candidate(a, b, order)
    return (spec, producer.certify_divisor_bound(spec), lift,
            certify_cyclic_quotient(lift)["certificate"])


def _refused(lift, result, status="invalid_record"):
    assert result["status"] == status and result["reason"]
    assert all(result[k] is None for k in ("chart_certificate", "coordinates", "boundary_multiplier",
                                            "operator", "weight", "dual", "dual_weight"))
    assert check_cyclic_logical(lift, result)["status"] == "no_evidence"


@pytest.mark.parametrize("a,b,block", [
    ((0, 2), (0, 1), 1), ((0, 3), (0, 2), 0), ((0, 2), (0, 2), 0),
])
def test_repeated_root_placement_avoids_the_stabilizer_block(a, b, block):
    spec, proof, lift, cert = _instance(a, b)
    row = materialize_divisor_bound(spec, proof, lift, cert)
    assert row["schema"] == TRANSLATE_SCHEMA and row["status"] == "logical"
    assert row["sector"] == "z" and row["operator"] == list(range(4 * block, 4 * block + 4))
    assert check_cyclic_logical(lift, row)["status"] == "checked"
    code = lift.lower()
    assert code.hz.contains(0b1111) == (block == 1)
    assert not code.hz.contains(0b1111 << (block * 4))
    assert to_native_cyclic_witness(lift, row, code=code)["status"] == "checked"


@pytest.mark.parametrize("a,b,site", [
    ((), (), 0), ((), (0, 1), 0), ((0, 2), (), 4),
])
def test_empty_syndrome_columns_realize_a_single_site(a, b, site):
    args = _instance(a, b, divisor=1)
    result = materialize_divisor_bound(*args)
    assert result["operator"] == [site] and result["weight"] == 1
    assert check_cyclic_logical(args[2], result)["status"] == "checked"


def test_noncanonical_class_representative_needs_its_multiplier():
    args = _instance((0, 2), (0, 1), order=3)
    result = materialize_divisor_bound(*args)
    assert result["operator"] == [0, 1, 2] and result["boundary_multiplier"] == "0x2"
    assert check_cyclic_logical(args[2], result)["status"] == "checked"
    wrong = dict(result, boundary_multiplier="0x0")
    assert check_cyclic_logical(args[2], wrong)["status"] == "invalid_record"


@pytest.mark.parametrize("order,divisor,a,b,method,weight", [
    (6, 0x1b, (0, 2, 3, 5), (0, 1, 3, 4), "period", 2),
    (512, 1 | (1 << 256), (0, 256), (0, 256), "cofactor", 2),
    (4, 1, (0, 2), (0, 1), "cofactor", 4),
])
def test_period_repeated_root_and_parity_strengthened_bounds(order, divisor, a, b, method, weight):
    args = _instance(a, b, order, divisor)
    assert args[1]["method"] == method
    row = materialize_divisor_bound(*args)
    assert row["status"] == "logical" and row["weight"] == weight
    assert check_cyclic_logical(args[2], row)["status"] == "checked"


def test_divisor_must_divide_the_z_chart_even_when_x_has_the_right_factor():
    args = _instance((0, 1, 3), (0, 4, 6), 7, 0xb)
    assert args[3]["sectors"]["x"]["g"] == "0xb"
    assert args[3]["sectors"]["z"]["g"] == "0xd"
    _refused(args[2], materialize_divisor_bound(*args))
    good = _instance((0, 4, 6), (0, 1, 3), 7, 0xb)
    assert materialize_divisor_bound(*good)["status"] == "logical"


def test_membership_tests_order_both_weights_anchors_and_the_z_divisor():
    spec, proof, lift, cert = _instance((0, 2), (0, 2), divisor=5)
    _refused(lift, materialize_divisor_bound(replace(spec, anchored=False), proof, lift, cert))
    for alternate in (
        _candidate((0, 2), (0, 2), 8), _candidate((0, 1, 2, 3), (0, 2), 4),
        _candidate((0, 2), (0, 1, 2, 3), 4), _candidate((1, 3), (0, 2), 4),
        _candidate((0, 2), (1, 3), 4), _candidate((0, 3), (0, 1), 4),
    ):
        other_chart = certify_cyclic_quotient(alternate)["certificate"]
        assert other_chart["claim"]["k"] > 0
        _refused(alternate, materialize_divisor_bound(spec, proof, alternate, other_chart))
        _refused(alternate, materialize_divisor_bound(spec, proof, alternate, cert))
    unanchored = _instance((1, 3), (1, 3), divisor=5, anchored=False)
    assert materialize_divisor_bound(*unanchored)["status"] == "logical"


def test_k_zero_and_altered_proofs_never_supply_a_logical():
    args = _instance((), (0,), divisor=1)
    assert args[3]["claim"]["k"] == 0
    _refused(args[2], materialize_divisor_bound(*args))
    unavailable = _instance((0, 1, 2), (0, 1, 2), order=3, divisor=1)
    assert unavailable[1]["status"] == "unavailable" and unavailable[3]["claim"]["k"] > 0
    _refused(unavailable[2], materialize_divisor_bound(*unavailable))
    spec, proof, lift, cert = _instance((0, 2), (0, 1))
    for forged in (dict(proof, word="0x1"), dict(proof, upper_bound=True)):
        _refused(lift, materialize_divisor_bound(spec, forged, lift, cert))
    bad = dict(cert, source="0" * 64)
    _refused(lift, materialize_divisor_bound(spec, proof, lift, bad))


def test_bound_reader_and_materialization_share_one_step_allowance():
    args = _instance((0, 2), (0, 1))
    bound = check_divisor_bound(*args[:2])
    complete = materialize_divisor_bound(*args)
    assert complete["steps"] > bound["steps"] > 0
    size = complete["weight"] + complete["dual_weight"]
    limits = CyclicQuotientLimits(max_steps=complete["steps"], max_output_sites=size)
    assert materialize_divisor_bound(*args, limits=limits)["status"] == "logical"
    for policy in (dict(max_order=3), dict(max_terms=3), dict(max_steps=0),
                   dict(max_steps=bound["steps"]), dict(max_steps=complete["steps"] - 1),
                   dict(max_output_sites=size - 1), dict(max_output_sites=0)):
        limited = replace(limits, **policy)
        result = materialize_divisor_bound(*args, limits=limited)
        _refused(args[2], result, "budget_exhausted")
        assert result["steps"] <= limited.max_steps


def test_a2_can_be_verified_and_reused_without_polynomial_production_or_lowering(monkeypatch):
    spec, proof, lift, cert = _instance((0, 41, 47, 49, 62), (0, 3, 13, 20, 42), 63, 0x7c39)

    def forbidden(*args, **kwargs):
        pytest.fail("unexpected producer or physical expansion")

    monkeypatch.setattr(producer, "certify_divisor_bound", forbidden)
    monkeypatch.setattr(chart, "_produce_sector", forbidden)
    for name in ("lower", "sparse_checks", "symbolic_checks"):
        monkeypatch.setattr(LiftedProduct, name, forbidden)
    witness = materialize_divisor_bound(spec, proof, lift, cert)
    assert witness["weight"] == proof["upper_bound"] == 22
    assert check_cyclic_logical(lift, witness)["status"] == "checked"
    plan = Program.from_dict(cyclic_program(lift, cert, [witness]))
    result = execute(plan, limits=ExecutionLimits(max_axis=0, max_matrix_bits=0))
    review = inspect_run(plan, result)
    assert review["status"] == "checked"
    fact = next(c for c in review["claims"] if c["node"] == "proof_0")
    assert fact["upper_bound"] == min(witness["weight"], witness["dual_weight"])
