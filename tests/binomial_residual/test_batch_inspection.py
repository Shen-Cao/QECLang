from copy import deepcopy
from dataclasses import replace

import pytest

from qeclang.analysis.binomial_distance import certify_binomial_distance
from qeclang.analysis.binomial_residual import PAULI_SCHEMA
from qeclang.analysis.binomial_residual import euler_check, prepared_check
from qeclang.analysis.binomial_residual.batch import run_residual_batch
from qeclang.analysis.binomial_residual.batch_check import check_residual_batch
from qeclang.analysis.binomial_residual.workload import WORKLOAD_SCHEMA, ResidualBatchLimits
from qeclang.experiments.study import _candidate


def word(x=(), z=()):
    return dict(schema=PAULI_SCHEMA, x=list(x), z=list(z))


def job(error, correction=None):
    return dict(error=error, correction=correction)


@pytest.fixture
def source():
    code = _candidate((0, 1), (0, 5), 13)
    cert = certify_binomial_distance(code)["certificate"]
    loop = word(z=[1, 2, 13, 18, 23])
    workload = dict(schema=WORKLOAD_SCHEMA, jobs=[
        job(word()), job(word([0], [0])), job(loop, loop), job(loop)])
    return code, cert, workload


def test_batch_prepares_one_euler_chart_and_matches_correct_ordered_results(source, monkeypatch):
    code, cert, jobs = source
    batch = run_residual_batch(code, cert, jobs)
    calls = []
    for module, name in ((prepared_check, "check_binomial_distance"), (euler_check, "prefix_radices"),
                         (euler_check, "prepare_section")):
        original = getattr(module, name)

        def once(*args, _call=original, _name=name, **kwargs):
            calls.append(_name)
            return _call(*args, **kwargs)

        monkeypatch.setattr(module, name, once)
    report = check_residual_batch(code, jobs, batch)
    assert report["status"] == "checked" and report["verified_count"] == 4
    assert report["classification_counts"] == {"stabilizer": 2, "logical": 1, "detectable": 1}
    assert report["usage"]["steps"] == report["preparation_usage"]["steps"]+1
    assert calls == ["check_binomial_distance", "prefix_radices", "prepare_section"]


def test_external_order_identity_keeps_equal_residuals_distinct_and_authenticates_suffix(source):
    code, cert, work = source
    full = run_residual_batch(code, cert, work)
    partial = run_residual_batch(code, cert, work, limits=ResidualBatchLimits(max_cases=1))
    same_physics = deepcopy(work)
    same_physics["jobs"][0] = job(word(), word())  # Same residual, different explicit correction.
    suffix = deepcopy(work)
    suffix["jobs"][2], suffix["jobs"][3] = suffix["jobs"][3], suffix["jobs"][2]
    for workload, receipt in ((same_physics, full), (suffix, partial),
                              (dict(work, jobs=work["jobs"][:-1]), partial)):
        rejected = check_residual_batch(code, workload, receipt, allow_prefix=True)
        assert rejected["status"] == "invalid_record" and rejected["verified_count"] == 0
    repeated = dict(work, jobs=[work["jobs"][1], work["jobs"][1]])
    rows = run_residual_batch(code, cert, repeated)
    assert rows["rows"][0]["job_digest"] != rows["rows"][1]["job_digest"]
    rows["rows"][1]["job_digest"] = rows["rows"][0]["job_digest"]
    assert check_residual_batch(code, repeated, rows)["status"] == "invalid_record"


def test_missing_extra_reordered_and_cryptographically_rebound_false_rows(source):
    code, cert, jobs = source
    full = run_residual_batch(code, cert, jobs)
    left, right = full["rows"][1:3]
    variants = [
        dict(full, rows=full["rows"][:-1]), dict(full, rows=full["rows"]+[right]),
        dict(full, rows=[full["rows"][0], right, left, full["rows"][3]]),
        dict(full, basis=[[13, 0], [0, 1]]), dict(full, declared_jobs=True),
        dict(full, source="f"*64), dict(full, workload_digest="0"*64)]
    for receipt in variants:
        assert check_residual_batch(code, jobs, receipt, allow_prefix=True)["status"] == "invalid_record"
    forged = deepcopy(full)
    forged["rows"][1] = dict(right, ordinal=left["ordinal"], job_digest=left["job_digest"])
    rejected = check_residual_batch(code, jobs, forged)
    assert rejected["status"] == "invalid_record" and rejected["verified_count"] == 1
    other = _candidate((0, 1), (0, 4), 13)
    assert check_residual_batch(other, jobs, full)["status"] == "invalid_record"


def test_strict_explicit_stops_and_case_budget_boundaries(source):
    code, cert, jobs = source
    cut = run_residual_batch(code, cert, jobs, limits=ResidualBatchLimits(max_cases=2))
    strict = check_residual_batch(code, jobs, cut)
    permitted = check_residual_batch(code, jobs, cut, allow_prefix=True)
    assert strict["status"] == "incomplete" and permitted["status"] == "checked_prefix"
    assert permitted["verified_count"] == strict["verified_count"] == 2
    assert permitted["historical_stop"]["ordinal"] == 2
    for change in ({"kind": "budget_exhausted"}, {"ordinal": 3}, {"ordinal": True},
                   {"job_digest": cut["rows"][0]["job_digest"]}, {"usage": cut["preparation_usage"]}):
        bad = dict(cut, stop={**cut["stop"], **change})
        assert check_residual_batch(code, jobs, bad, allow_prefix=True)["status"] == "invalid_record"
    assert check_residual_batch(code, jobs, dict(cut, status="complete", stop=None))["status"] == "invalid_record"
    zero = run_residual_batch(code, cert, jobs, limits=ResidualBatchLimits(max_cases=0))
    assert check_residual_batch(code, jobs, zero, allow_prefix=True)["verified_count"] == 0
    empty = dict(jobs, jobs=[])
    complete = run_residual_batch(code, cert, empty, limits=ResidualBatchLimits(max_cases=0))
    assert check_residual_batch(code, empty, complete)["status"] == "checked"


def test_separate_reader_setup_input_coordinates_case_count_and_total_limits(source):
    code, cert, jobs = source
    full = run_residual_batch(code, cert, jobs)
    defaults = ResidualBatchLimits()
    observed = check_residual_batch(code, jobs, full)
    u = observed["usage"]
    exact = replace(defaults, max_declared_jobs=4, max_declared_sites=u["input_sites"], max_cases=4,
                    analysis=replace(defaults.analysis, max_input_sites=u["input_sites"],
                                     max_coordinate_steps=u["coordinate_steps"], max_steps=u["steps"]))
    assert check_residual_batch(code, jobs, full, limits=exact)["status"] == "checked"
    for key in ("max_input_sites", "max_coordinate_steps", "max_steps"):
        policy = replace(exact, analysis=replace(exact.analysis, **{key: getattr(exact.analysis, key)-1}))
        refused = check_residual_batch(code, jobs, full, limits=policy, allow_prefix=True)
        assert refused["status"] == "budget_exhausted" and refused["verified_count"] == 3
    assert check_residual_batch(code, jobs, full, limits=replace(exact, max_cases=3))["verified_count"] == 3
    for key in ("max_declared_jobs", "max_declared_sites"):
        r = check_residual_batch(code, jobs, full, limits=replace(exact, **{key: getattr(exact, key)-1}))
        assert r["status"] == "budget_exhausted" and r["verified_count"] == 0
    refused = run_residual_batch(code, cert, jobs, limits=replace(defaults, max_declared_jobs=0))
    assert check_residual_batch(code, jobs, refused)["status"] == "no_evidence"
    assert check_residual_batch(code, jobs, dict(refused, basis=full["basis"]))["status"] == "invalid_record"


def test_history_reconciles_partial_attempts_and_scientifically_plausible_fake_setup(source):
    code, cert, jobs = source
    defaults = ResidualBatchLimits()
    full = run_residual_batch(code, cert, jobs)
    old = full["preparation_usage"]["steps"]
    forged = deepcopy(full)
    # All declared totals and ceilings reconcile, but source/section compilation required more work.
    forged["preparation_usage"]["steps"] = 1
    forged["usage"]["steps"] -= old-1
    forged["limits"]["analysis"]["max_steps"] = forged["usage"]["steps"]
    assert check_residual_batch(code, jobs, forged)["status"] == "invalid_record"
    for policy in (replace(defaults, analysis=replace(defaults.analysis, max_input_sites=1)),
                   replace(defaults, analysis=replace(defaults.analysis, max_coordinate_steps=1))):
        stopped = run_residual_batch(code, cert, jobs, limits=policy)
        assert stopped["stop"]["kind"] == "budget_exhausted"
        good = check_residual_batch(code, jobs, stopped, allow_prefix=True)
        assert good["status"] == "checked_prefix" and good["verified_count"] == 1
        bad = deepcopy(stopped)
        bad["usage"]["steps"] += 1
        assert check_residual_batch(code, jobs, bad, allow_prefix=True)["status"] == "invalid_record"
