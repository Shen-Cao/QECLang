from concurrent.futures import ThreadPoolExecutor
from dataclasses import FrozenInstanceError, replace

import pytest

from qeclang.analysis import binomial_distance
from qeclang.analysis.binomial_residual import BinomialResidualLimits, PAULI_SCHEMA, classify_binomial_residual
from qeclang.analysis.binomial_residual import euler_check, prepared_check
from qeclang.analysis.binomial_residual.check import check_binomial_residual
from qeclang.analysis.binomial_residual.prepared_check import FACT_FIELDS, prepare_binomial_residual_reader
from qeclang.experiments.study import _candidate


def test_context_frozen_detached_reentrant_and_no_scientific_preparation_per_shot(monkeypatch):
    lift = _candidate((0, 1), (0, 5), 13)
    cert = binomial_distance.certify_binomial_distance(lift)["certificate"]
    closed = {"schema": PAULI_SCHEMA, "x": [], "z": [1, 2, 13, 18, 23]}
    opened = {"schema": PAULI_SCHEMA, "x": [0], "z": [0]}
    reference = [classify_binomial_residual(lift, cert, job) for job in (closed, opened)]
    one_shot = [check_binomial_residual(lift, record) for record in reference]
    prep = prepare_binomial_residual_reader(lift, cert)
    assert prep.status == "prepared" and prep.context.preparation_usage == prep.usage
    ctx = prep.context
    copy = ctx.distance_certificate
    cert["basis"].clear()
    copy["claim"]["distance"] = 100
    prep.usage["steps"] = 0
    assert len(ctx.distance_certificate["basis"]) == 2 and ctx.distance_certificate["claim"]["distance"] == 5
    assert prep.usage["steps"] > 0 and not hasattr(ctx, "__dict__")
    with pytest.raises((AttributeError, FrozenInstanceError)):
        ctx.source = "forged"
    with pytest.raises(TypeError):
        prepared_check.PreparedResidualReader()

    def fail(*_args, **_kwargs):
        pytest.fail("prepared inspection called a structural checker or producer")

    monkeypatch.setattr(prepared_check, "check_binomial_distance", fail)
    monkeypatch.setattr(euler_check, "prepare_section", fail)
    monkeypatch.setattr(euler_check, "prefix_radices", fail)
    monkeypatch.setattr(euler_check, "canonical_basis", fail)
    facts = [{k: record[k] for k in FACT_FIELDS} for record in reference]
    with ThreadPoolExecutor(max_workers=2) as pool:
        checks = list(pool.map(ctx.check, [closed, opened]*4, facts*4))
    for i, checked in enumerate(checks):
        assert checked["status"] == "checked"
        assert all(checked[k] == one_shot[i%2][k] for k in ("source", "basis", *FACT_FIELDS))
    checks[0]["logical_components"].clear()
    assert ctx.check(closed, facts[0])["logical_components"]
    dishonest = dict(facts[1], weight=True)
    rejected = ctx.check(opened, dishonest)
    assert rejected["status"] == "invalid_record" and rejected["source"] is None


def test_preparation_and_row_limits_are_separate_and_source_remains_bound():
    lift = _candidate((0, 1), (0, 5), 13)
    cert = binomial_distance.certify_binomial_distance(lift)["certificate"]
    source = prepare_binomial_residual_reader(lift, cert)
    limits = BinomialResidualLimits(max_steps=source.usage["steps"])
    assert prepare_binomial_residual_reader(lift, cert, limits=limits).status == "prepared"
    stopped = prepare_binomial_residual_reader(lift, cert, limits=replace(limits, max_steps=limits.max_steps-1))
    assert stopped.status == "budget_exhausted" and stopped.context is None
    bad = prepare_binomial_residual_reader(_candidate((0, 1), (0, 4), 13), cert)
    assert bad.status == "invalid_record" and bad.context is None
    job = {"schema": PAULI_SCHEMA, "x": [0], "z": [0]}
    expected = classify_binomial_residual(lift, cert, job)
    facts = {k: expected[k] for k in FACT_FIELDS}
    # Distinct from the one-time preparation charge: this open job needs zero arithmetic steps.
    r = source.context.check(job, facts, limits=replace(limits, max_steps=0))
    assert r["status"] == "checked" and r["usage"]["steps"] == 0
    for field in ("max_input_sites", "max_integer_bits", "max_factors", "max_coordinate_steps"):
        refused = source.context.check(job, facts, limits=replace(limits, **{field: 0}))
        assert refused["status"] == "budget_exhausted" and refused["weight"] is None
