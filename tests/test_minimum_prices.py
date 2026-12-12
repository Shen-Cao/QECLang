"""Control numerical price proposals independently of the integer checker."""
import builtins
import sys
from types import SimpleNamespace

import pytest

from qeclang.algebra import BinaryMatrix
from qeclang.decoding.minimum_certificate import check_minimum_correction
from qeclang.decoding.minimum_prices import propose_minimum_correction as propose


# The first three demands require distinct sites. Row four overlaps every
# one and must be priced down to obtain the strict gap to weight two.
STAR = BinaryMatrix((17, 2, 4, 15, 0), 5)


def test_elementary_prices_and_optional_parity_require_no_numerical_backend(monkeypatch):
    original = builtins.__import__

    def guarded(name, *args, **kwargs):
        if name.split(".")[0] in ("numpy", "scipy"):
            pytest.fail("unnecessary numerical dependency")
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", guarded)
    for checks, syndrome, word, expected in (
        (BinaryMatrix.zeros(0, 0), 0, 0, None),
        (BinaryMatrix.identity(4), 5, 5, None),
        (BinaryMatrix((1, 1, 1, 1, 2, 4), 4), 63, 7, None),
        (BinaryMatrix((1, 2, 4, 7), 3), 15, 7, [0, 1, 2]),
        (BinaryMatrix((1, 2, 4, 7, 7), 3), 31, 7, [0, 1, 2, 3, 4]),
    ):
        proof = propose(checks, syndrome, word)
        assert check_minimum_correction(checks, syndrome, proof)
        assert proof["parity_rows"] == expected
    assert propose(STAR, 15, 7, max_entries=28) is None
    assert propose(STAR, 15, 7, max_iterations=0) is None


def test_absent_backend_or_degenerate_solution_yields_no_claim(monkeypatch):
    monkeypatch.setitem(sys.modules, "scipy.optimize", None)
    assert propose(STAR, 15, 7) is None
    assert propose(BinaryMatrix((3,), 2), 0, 3) is None


def test_guarded_transpose_for_a_parity_subset(monkeypatch):
    checks = BinaryMatrix((1, 2, 4, 7, *(1 << i for i in range(3, 64))), 64)
    proof = propose(checks, 15, 7, max_iterations=0)
    assert proof["parity_rows"] and check_minimum_correction(checks, 15, proof)

    def forbidden(*args):
        pytest.fail("allocated the transposed solve beyond max_bits")

    monkeypatch.setattr(BinaryMatrix, "transpose", forbidden)
    assert propose(checks, 15, 7, max_bits=14_000, max_iterations=0) is None


def test_real_dual_solver_at_exact_dense_input_cap(monkeypatch):
    optimize = pytest.importorskip("scipy.optimize")
    solve = optimize.linprog
    calls = []

    def inspect(c, **kwargs):
        assert c.tolist() == [-1.] * 4
        assert kwargs["A_ub"].shape == (5, 4) and kwargs["b_ub"].tolist() == [1.] * 5
        calls.append(kwargs["options"]["maxiter"])
        return solve(c, **kwargs)

    monkeypatch.setattr(optimize, "linprog", inspect)
    proof = propose(STAR, 15, 7, max_entries=29, max_iterations=100)
    assert calls == [100] and check_minimum_correction(STAR, 15, proof)
    assert proof["parity_rows"] is None and proof["prices"][-1] == 0
    assert sum(proof["prices"]) > 2 * proof["capacity"]


@pytest.mark.parametrize("override", [
    {"success": False}, {"status": 1}, {"nit": 10_001}, {"fun": float("inf")},
    {"x": [1., 1., float("nan"), 0.]}, {"x": [1., 1., float("inf"), 0.]},
    {"x": [1., 1., 1., -1e-15]}, {"x": [1., 1., 1.]}, {"x": [[1., 1., 1., 0.]]},
    {"x": [True, True, True, False]}, {"x": [0.8, 0.8, 0.8, 0.6]},
    {"x": [0.25] * 4, "fun": -1.},  # feasible, but exactly on the excluded threshold
])
def test_invalid_or_insufficient_solver_hints_cannot_certify(monkeypatch, override):
    optimize = pytest.importorskip("scipy.optimize")
    import numpy as np
    output = {"success": True, "status": 0, "nit": 3, "fun": -3., "x": [1., 1., 1., 0.], **override}
    output["x"] = np.array(output["x"])
    monkeypatch.setattr(optimize, "linprog", lambda *a, **k: SimpleNamespace(**output))
    assert propose(STAR, 15, 7) is None


def test_exact_rounding_and_recomputed_capacity(monkeypatch):
    optimize = pytest.importorskip("scipy.optimize")
    import numpy as np
    values = np.array([1., 1., 1., 0.])

    def solve(*args, **kwargs):
        return SimpleNamespace(success=True, status=0, nit=1, x=values, fun=-values.sum())

    monkeypatch.setattr(optimize, "linprog", solve)
    proof = propose(STAR, 15, 7, scale=2**63-1)
    assert proof["capacity"] == 2**63-1 and check_minimum_correction(STAR, 15, proof)
    values[3] = 1e-9
    proof = propose(STAR, 15, 7, scale=10**9)
    assert proof["capacity"] == 10**9 + 1 and check_minimum_correction(STAR, 15, proof)


@pytest.mark.parametrize("options", [
    {"scale": 0}, {"scale": 2**63}, {"scale": True}, {"max_entries": -1},
    {"max_iterations": 2**31}, {"max_iterations": False}, {"max_bits": 0}, {"max_axis": 4},
])
def test_invalid_limits(options):
    with pytest.raises(ValueError):
        propose(STAR, 15, 7, **options)


def test_incorrect_correction_is_an_input_error():
    with pytest.raises(ValueError, match="syndrome"):
        propose(STAR, 15, 1)
