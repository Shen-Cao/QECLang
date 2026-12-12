from dataclasses import asdict

import pytest

from qeclang.workflow import (
    CyclicExecutionLimits, CyclicInspectionLimits, ExecutionLimits, InspectionLimits,
    Program, execute, inspect_run, replay,
)
from qeclang.workflow.budget import CYCLIC_COUNTERS


@pytest.mark.parametrize("policy", [CyclicExecutionLimits, CyclicInspectionLimits])
@pytest.mark.parametrize("resource", CYCLIC_COUNTERS)
def test_cumulative_cyclic_limits_are_explicit_nonnegative_integers(policy, resource):
    for invalid in (-1, True, 1.5):
        with pytest.raises(ValueError):
            policy(**{"max_" + resource: invalid})


def test_css_study_policies_and_charge_shapes_stay_unchanged():
    program = Program.from_dict({"schema": "qeclang.program.v1", "nodes": [
        {"id": "code", "op": "css.literal", "inputs": [], "params": {"code": {
            "schema": "qeclang.code.v1", "kind": "css", "n": 2, "hx": [[0, 1]], "hz": []}}},
    ], "outputs": ["code"]})
    run = execute(program)
    checked = inspect_run(program, run)
    assert checked["status"] == "checked" and replay(program, run)
    assert run["ledger"]["limits"] == asdict(ExecutionLimits())
    for resource in CYCLIC_COUNTERS:
        assert "max_" + resource not in run["ledger"]["limits"]
        assert "max_" + resource not in asdict(InspectionLimits())
        for view in (run["trace"][0]["spent"], run["ledger"]["used"], checked["reader_usage"]):
            assert resource not in view
