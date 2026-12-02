"""Large sparse, repeated-root, boundary, witness and refusal controls."""
from collections import Counter
from copy import deepcopy
from dataclasses import replace

from benchmark_binomial_distance import forbid_physical_lowering, require
from cyclic_quotient import physical_oracle as physical
from cyclic_quotient.verification import LIMITS, pauli, residual, setup, synthesis, timed
from qeclang.analysis.cyclic_quotient import certify_cyclic_quotient, check_cyclic_quotient, synthesize_cyclic_logical
from qeclang.analysis.cyclic_quotient.logical_check import check_cyclic_logical
from qeclang.analysis.cyclic_quotient.residual import classify_cyclic_residual, check_cyclic_residual
from qeclang.experiments.study import _candidate


def large():
    order, a, b = 4096, (0, 16), (0, 1, 3, 16, 17, 19)
    row = {"kind": "large", "case": "repeated_root_4096", "order": order, "a": a, "b": b,
           "nanoseconds": Counter(), "status": "error"}
    try:
        with forbid_physical_lowering():
            lift, cert, _ = setup(row, order, a, b, expand=False)
            require(row["reader"]["k"] == 32 and cert["sectors"]["x"]["g"] == cert["sectors"]["z"]["g"] == "0x10001",
                    "the two repeated-root divisors differ from 1+x^16")
            left, right = sum(1 << i for i in a), sum(1 << ((-i) % order) for i in b)
            op = left | (right << order)
            r = row["boundary_residual"] = timed(row, "residual_producer", classify_cyclic_residual,
                                                 lift, cert, pauli(op), limits=LIMITS)
            verified = row["boundary_reader"] = timed(row, "residual_reader", check_cyclic_residual, lift, r, limits=LIMITS)
            require(verified["status"] == "checked" and r["classification"] == "stabilizer"
                    and r["coordinates"] == {"x": ["0x0", "0x0"], "z": ["0x0", "0x0"]},
                    "a sparse raw generator acquired a nonzero class")
            rho = int(r["stabilizer_multipliers"]["x"], 16)
            require(physical.multiply_by_translates(left, rho, order) == left
                    and physical.multiply_by_translates(right, rho, order) == right,
                    "the retained row polynomial does not reconstruct the sparse input")
            witness = row["logical"] = timed(row, "logical_producer", synthesize_cyclic_logical,
                lift, cert, sector="x", coordinates=["0x1", "0x0"], limits=LIMITS)
            row["logical_reader"] = timed(row, "logical_reader", check_cyclic_logical, lift, witness, limits=LIMITS)
            require(witness["status"] == "logical" and row["logical_reader"]["status"] == "checked",
                    "large case did not produce a checked witness")
            row["status"] = "checked"
    except Exception as exc:
        row["error"] = {"type": type(exc).__name__, "reason": str(exc)[:4096]}
    return row


def controls():
    a, b = (0, 4, 6), (0, 1, 3)
    row = {"kind": "control", "case": "mixed_y_correction", "nanoseconds": Counter()}
    lift, cert, sectors = setup(row, 7, a, b, expand=True)
    x, z = sectors["x"].logical[0], sectors["z"].logical[-1]
    result, inspection = residual(row, lift, cert, sectors, x ^ 1, z ^ 1, corr=(1, 1))
    require(result["classification"] == "logical" and all(any(int(v, 16) for v in c) for c in result["coordinates"].values()),
            "mixed corrected residual lost a sector")
    yield {**row, "result": result, "inspection": inspection, "status": "checked"}
    logical, _ = synthesis(row, lift, cert, "x", sectors["x"], 1)
    bad_chart = deepcopy(cert)
    bad_chart["claim"]["k"] += 1
    bezout = deepcopy(cert)
    field = bezout["sectors"]["x"]
    field["alpha"] = hex(int(field["alpha"], 16) ^ int(field["t_prime"], 16))
    field["beta"] = hex(int(field["beta"], 16) ^ int(field["s_prime"], 16))
    wrong_boundary = deepcopy(result)
    wrong_boundary["stabilizer_multipliers"]["x"] = hex(1 ^ int(result["stabilizer_multipliers"]["x"], 16))
    wrong_coordinate = deepcopy(result)
    wrong_coordinate["coordinates"]["z"][1] = hex(1 ^ int(result["coordinates"]["z"][1], 16))
    bad_dual = deepcopy(logical)
    bad_dual.update(dual=[], dual_weight=0)
    checks = (
        ("degree_limit", "budget_exhausted", certify_cyclic_quotient, (_candidate([0], [0], 2**31+1),), {}, LIMITS),
        ("term_limit", "budget_exhausted", certify_cyclic_quotient, (lift,), {}, replace(LIMITS, max_terms=1)),
        ("zero_reader_steps", "budget_exhausted", check_cyclic_quotient, (lift, cert), {}, replace(LIMITS, max_steps=0)),
        ("changed_k", "invalid_record", check_cyclic_quotient, (lift, bad_chart), {}, LIMITS),
        ("noncanonical_bezout", "invalid_record", check_cyclic_quotient, (lift, bezout), {}, LIMITS),
        ("noncanonical_coordinate", "invalid_record", synthesize_cyclic_logical, (lift, cert),
         {"sector": "x", "coordinates": ["0x8", "0x0"]}, LIMITS),
        ("logical_output_limit", "budget_exhausted", synthesize_cyclic_logical, (lift, cert),
         {"sector": "x", "coordinates": ["0x1", "0x0"]}, replace(LIMITS, max_output_sites=0)),
        ("input_cancellation_quota", "budget_exhausted", classify_cyclic_residual, (lift, cert, pauli(1, 1)),
         {"correction": pauli(1, 1)}, replace(LIMITS, max_input_sites=3)),
        ("syndrome_output_limit", "budget_exhausted", classify_cyclic_residual, (lift, cert, pauli(1)),
         {}, replace(LIMITS, max_output_sites=0)),
        ("altered_boundary_multiplier", "invalid_record", check_cyclic_residual, (lift, wrong_boundary), {}, LIMITS),
        ("altered_coordinate", "invalid_record", check_cyclic_residual, (lift, wrong_coordinate), {}, LIMITS),
        ("nonconjugate", "invalid_record", check_cyclic_logical, (lift, bad_dual), {}, LIMITS),
    )
    for name, expected, function, args, kwargs, policy in checks:
        with forbid_physical_lowering():
            result = function(*args, **kwargs, limits=policy)
        yield {"kind": "control", "case": name, "expected": expected, "result": result,
               "status": "checked" if result["status"] == expected else "error"}
