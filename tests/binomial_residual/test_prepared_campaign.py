from importlib import import_module
from pathlib import Path

import pytest


@pytest.fixture
def modules(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[2] / "scripts"))
    return import_module("binomial.prepared_workloads"), import_module("binomial.prepared_methods")


def test_matched_methods_check_the_same_huge_coset_and_include_external_work_bytes(modules):
    inputs, methods = modules
    data = inputs.hidden()
    jobs = data["jobs"][21:25]
    work = {"schema": inputs.WORKLOAD_SCHEMA, "jobs": jobs}
    outputs = [methods.measure(mode, data, work, data["expected"][21:25])[0]
               for mode in ("one_shot", "prepared", "batch")]
    assert len({r["fact_digest"] for r in outputs}) == 1
    assert all(r["wire_bytes"]["external_workload"] == methods.nbytes(work) for r in outputs)
    assert outputs[1]["producer_usage"]["steps"] == outputs[1]["producer_preparation_usage"]["steps"]
    assert all(row["nanoseconds"]["total"] == row["nanoseconds"]["producer_including_setup"]
               + row["nanoseconds"]["reader_including_setup"] for row in outputs)


def test_experiment_rejects_an_incorrect_expected_sector_winding(modules):
    inputs, methods = modules
    data = inputs.hidden()
    work = {"schema": inputs.WORKLOAD_SCHEMA, "jobs": [data["jobs"][2]]}
    wrong = [{**data["expected"][2], "logical_components": []}]
    with pytest.raises(ValueError, match="physical or analytic oracle|different facts"):
        methods.measure("prepared", data, work, wrong)
