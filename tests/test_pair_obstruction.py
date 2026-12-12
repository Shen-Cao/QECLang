from itertools import product
import json
import sys
from types import SimpleNamespace

import pytest

from qeclang.algebra import BinaryMatrix, SparseBinaryMatrix
from qeclang.analysis.certificate_io import presentation_fingerprint
from qeclang.decoding.minimum_certificate import MinimumLimitExceeded
from qeclang.decoding.redundant import obstruction


TOY = BinaryMatrix((14, 13, 11, 7, 3), 4)


def _record(checks=TOY, syndrome=15, correction=15, charges=None, capacity=1):
    return dict(schema="qeclang.pair_obstruction.v1", source=presentation_fingerprint(checks),
                syndrome=hex(syndrome), correction=hex(correction), weight=correction.bit_count(),
                charges=[0, 0, 1, 1] if charges is None else charges, capacity=capacity)


def test_fractional_cover_at_equality_with_no_integral_cover_that_small():
    # The first four equations force the low four bits. The last row
    # complements each violated triple to another violated triple.
    checks = BinaryMatrix((7, 11, 13, 14, 49, 50, 52, 56, 63), 6)
    syndrome, word = 255, 15
    solutions = [x for x in range(64) if checks.matvec(x) == syndrome]
    assert min(x.bit_count() for x in solutions) == 4
    assert not any(all(x & r for r in checks.rows[:8]) for x in range(64) if x.bit_count() <= 2)
    record = _record(checks, syndrome, word, [1]*6, 3)
    assert obstruction.check_pair_obstruction(checks, syndrome, word, json.loads(json.dumps(record)))


def test_checker_cannot_be_used_as_a_minimality_claim():
    checks = BinaryMatrix((7,), 3)
    assert checks.matvec(1) == checks.matvec(7) == 1
    record = _record(checks, 1, 7, [1, 0, 0])
    assert obstruction.check_pair_obstruction(checks, 1, 7, record)


def test_every_opposite_pair_matters_and_original_rows_remain_required():
    assert obstruction.check_pair_obstruction(TOY, 15, 15, _record(), max_pairs=4)
    # The first two sites meet all violated original rows, but miss XORs
    # that isolate either of the two other sites.
    with pytest.raises(ValueError, match="load"):
        obstruction.check_pair_obstruction(TOY, 15, 15, _record(charges=[1, 1, 0, 0]))
    checks = BinaryMatrix((14, 3), 4)
    with pytest.raises(ValueError, match="load"):
        obstruction.check_pair_obstruction(checks, 1, 15, _record(checks, 1, 15, [1, 0, 0, 0]))
    # Compute all loads by directly XORing an unordered pair of rows.
    demands = (*TOY.rows[:4], *(r ^ TOY.rows[4] for r in TOY.rows[:4]))
    for charges in product(range(3), repeat=4):
        load = min(sum(c for i, c in enumerate(charges) if mask >> i & 1) for mask in demands)
        proof = _record(charges=list(charges), capacity=load)
        if load and sum(charges) <= 2*load:
            assert obstruction.check_pair_obstruction(TOY, 15, 15, proof)
        else:
            with pytest.raises(ValueError):
                obstruction.check_pair_obstruction(TOY, 15, 15, proof)


def test_bindings_and_canonical_fields_reject_aliases_and_forgery():
    for field, value in (
        ("source", "0"*64), ("schema", "other"), ("extra", 1), ("correction", "0x0f"),
        ("syndrome", "0xF"), ("weight", 4.0), ("capacity", True), ("capacity", 2),
        ("charges", (0, 0, 1, 1)), ("charges", [0, 0, 1]), ("charges", [0, 0, 1, True]),
        ("charges", [0, 0, 1, -1]), ("charges", [0, 0, 1, 2**63]),
    ):
        with pytest.raises(ValueError):
            obstruction.check_pair_obstruction(TOY, 15, 15, {**_record(), field: value})
    checks = BinaryMatrix((15, 1), 4)
    with pytest.raises(ValueError):
        obstruction.check_pair_obstruction(checks, 2, 15, _record())
    with pytest.raises(ValueError):
        obstruction.check_pair_obstruction(TOY, 15, 14, _record())
    with pytest.raises(ValueError):
        obstruction.check_pair_obstruction(SparseBinaryMatrix.from_packed(TOY), 15, 15, _record())


def test_no_demand_and_weight_two_release_no_obstruction():
    for checks, syndrome, word in ((BinaryMatrix((15,), 4), 0, 15), (BinaryMatrix.identity(2), 3, 3),
                                   (BinaryMatrix((), 0), 0, 0), (BinaryMatrix.identity(2), 1, 1)):
        assert obstruction.propose_pair_obstruction(checks, syndrome, word) is None
        with pytest.raises(ValueError):
            proof = _record(checks, syndrome, word, [1]*checks.ncols)
            obstruction.check_pair_obstruction(checks, syndrome, word, proof)


def test_limits_precede_optional_solver_and_enumeration(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("attempted a refused LP or row enumeration")

    monkeypatch.setattr(obstruction, "_propose", forbidden)
    monkeypatch.setattr(obstruction, "_demands", forbidden)
    for limits in ({"max_pairs": 3}, {"max_axis": 4}, {"max_bits": 1}):
        with pytest.raises(MinimumLimitExceeded):
            obstruction.propose_pair_obstruction(TOY, 15, 15, **limits)
        with pytest.raises(MinimumLimitExceeded):
            obstruction.check_pair_obstruction(TOY, 15, 15, _record(), **limits)
    for limits in ({"max_iterations": 0}, {"max_entries": 43}):
        assert obstruction.propose_pair_obstruction(TOY, 15, 15, **limits) is None
    for invalid in ({"max_pairs": False}, {"max_entries": -1}, {"max_iterations": 2**31}, {"scale": 0}):
        with pytest.raises(ValueError):
            obstruction.propose_pair_obstruction(TOY, 15, 15, **invalid)


def test_exact_check_survives_missing_solver(monkeypatch):
    monkeypatch.setitem(sys.modules, "scipy.optimize", None)
    assert obstruction.propose_pair_obstruction(TOY, 15, 15) is None
    assert obstruction.check_pair_obstruction(TOY, 15, 15, _record())


def test_optional_numerical_proposal_and_failed_rounding(monkeypatch):
    optimize = pytest.importorskip("scipy.optimize")
    import numpy as np

    proof = obstruction.propose_pair_obstruction(TOY, 15, 15, max_entries=44, max_pairs=4)
    assert proof is not None and obstruction.check_pair_obstruction(TOY, 15, 15, proof)
    result = SimpleNamespace(success=True, status=0, nit=1, x=np.array([-1e-12, 0., 1., 1.]), fun=2.)
    monkeypatch.setattr(optimize, "linprog", lambda *args, **kwargs: result)
    assert obstruction.propose_pair_obstruction(TOY, 15, 15, scale=1) == _record()
    result.x = np.array([0., 0., 1., np.nan])
    assert obstruction.propose_pair_obstruction(TOY, 15, 15) is None
    result.x = np.ones(4)
    result.fun = 4.
    assert obstruction.propose_pair_obstruction(TOY, 15, 15) is None
    result.x, result.fun = np.full(6, 1/3), 2.
    checks = BinaryMatrix((7, 11, 13, 14, 49, 50, 52, 56, 63), 6)
    assert obstruction.propose_pair_obstruction(checks, 255, 15, scale=1) is None
    assert obstruction.propose_pair_obstruction(checks, 255, 15, scale=3) == _record(checks, 255, 15, [1]*6, 3)
