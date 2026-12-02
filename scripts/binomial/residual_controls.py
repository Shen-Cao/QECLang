"""Explicit analytic, topological and resource controls for sparse residuals."""
from copy import deepcopy
from dataclasses import replace

from binomial import residual_oracle as oracle
from binomial.residual_protocol import LIMITS, Observations, subject
from benchmark_abelian_binomials import construction
from benchmark_binomial_distance import forbid_physical_lowering, require
from qeclang.analysis.binomial_distance import certify_binomial_distance, check_binomial_distance
from qeclang.analysis.binomial_residual import classify_binomial_residual
from qeclang.analysis.binomial_residual.check import check_binomial_residual
from qeclang.constructions.records import fingerprint


def homologous_controls():
    data = subject((4, 4), (2, 0), (0, 1), False)
    ref = data["oracle"]
    geom = ref["data"]
    z0 = ref["frames"][0]["z"][0]
    z1 = ref["frames"][1]["z"][0]
    shifted = oracle.walk(geom, "z", geom["q"], ref["basis"][0])
    require(shifted != z0 and ref["code"].hz.contains(shifted ^ z0), "same-component control is not homologous")
    cases = (("same_component", 0, z0 ^ shifted, None, "stabilizer"),
             ("different_components", 0, z0 ^ z1, None, "logical"),
             ("mixed_pair", ref["frames"][0]["x"][1], z0, None, "logical"),
             ("stabilizer_boundaries", ref["code"].hx.rows[0], ref["code"].hz.rows[0], None, "stabilizer"),
             ("wrong_correction_syndrome", 0, 0, (1, 0), "detectable"),
             ("nonzero_correction_cancels", 1, 1, (1, 1), "stabilizer"))
    for name, x, z, corr, expected in cases:
        seen = Observations(data)
        out, check = seen.packed(x, z, corr, 0, frame=True)
        require(out["classification"] == expected, "controlled residual has the wrong category")
        if name == "different_components":
            require(len(out["logical_components"]) == 2, "same winding in two components incorrectly cancelled")
        yield {"kind": "control", "case": name, "status": "checked", "result": out, "inspection": check}
    square = subject((2, 2), (1, 0), (0, 1), False)
    proof = deepcopy(square["proof"])
    proof["basis"].reverse()
    require(check_binomial_distance(square["lift"], proof)["status"] == "checked", "alternative reduced basis is invalid")
    z = square["oracle"]["frames"][0]["z"][0]
    original, _ = Observations(square).packed(0, z, None, 0)
    other, check = Observations(square).packed(0, z, None, 0, proof=proof)
    require(original["logical_components"] == other["logical_components"] and original["basis"] == other["basis"]
            and original["distance_certificate"]["basis"] != proof["basis"], "canonical class depended on incoming distance basis")
    yield {"kind": "control", "case": "alternative_reduced_basis", "status": "checked", "original": original,
           "alternative": other, "inspection": check}


def large_controls():
    t = 2**1023 + 1
    lift = construction((2, 3, t), ((0, 0, 0), (1, 0, 0)), ((0, 0, 0), (0, 1, 0)))
    proof = certify_binomial_distance(lift)["certificate"]
    last = t-1
    error = {"schema": "qeclang.sparse_pauli.v1", "x": [(3+j)*t+last for j in range(3)],
             "z": [last, 3*t+last]}
    data = {"lift": lift, "proof": proof, "source": fingerprint(lift)}
    expected = {"basis": [[2, 0], [0, 3]], "syndrome": {"x_checks": [], "z_checks": []}, "weight": 4,
                "classification": "logical", "logical_components": [{"component": last, "x": [0, 1], "z": [1, 0]}]}
    with forbid_physical_lowering():
        out, review = Observations(data).check(error, None, expected, 0)
        yield {"kind": "control", "case": "huge_mixed", "status": "checked", "result": out, "inspection": review}
        cancel, review = Observations(data).check(error, error, {**expected, "weight": 0, "classification": "stabilizer",
                                                                "logical_components": []}, 0)
        yield {"kind": "control", "case": "huge_cancellation", "status": "checked", "result": cancel, "inspection": review}
        wrong = deepcopy(out)
        wrong["logical_components"][0]["component"] = 0
        for name, expected_status, call, args, options in (
            ("wrong_component", "invalid_record", check_binomial_residual, (lift, wrong), {}),
            ("zero_producer_steps", "budget_exhausted", classify_binomial_residual, (lift, proof, error), {"limits": replace(LIMITS, max_steps=0)}),
            ("cancelled_input_quota", "budget_exhausted", classify_binomial_residual, (lift, proof, error),
             {"correction": error, "limits": replace(LIMITS, max_input_sites=9)}),
            ("reader_coordinate_limit", "budget_exhausted", check_binomial_residual, (lift, out),
             {"limits": replace(LIMITS, max_coordinate_steps=0)})):
            result = call(*args, **{"limits": LIMITS, **options})
            require(result["status"] == expected_status and result["classification"] is None, "control issued an unexpected classification")
            yield {"kind": "control", "case": name, "status": "checked", "result": result}
