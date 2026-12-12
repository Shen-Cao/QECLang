from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace

import pytest

from qeclang.analysis.cyclic_quotient import certify_cyclic_quotient
from qeclang.constructions.records import load
from qeclang.experiments.memory_pair.model import MemoryPairLimits
from qeclang.workflow import (
    CyclicExecutionLimits, CyclicInspectionLimits, ExecutionLimits, InspectionLimits,
    MemoryExecutionLimits, MemoryInspectionLimits, Program, execute, inspect_run, replay,
)
from qeclang.workflow.budget import (
    CYCLIC_COUNTERS, MEMORY_COUNTERS, MEMORY_OPTIONS, BudgetExceeded, Ledger, cyclic_policy, memory_policy,
)
from qeclang.workflow.cyclic.builder import cyclic_program
from qeclang.workflow.inspect_run import _Reader
from qeclang.workflow.lift_inspection import InspectionQuota


@pytest.mark.parametrize("base,cyclic,memory", [
    (ExecutionLimits, CyclicExecutionLimits, MemoryExecutionLimits),
    (InspectionLimits, CyclicInspectionLimits, MemoryInspectionLimits),
])
def test_memory_limits_preserve_base_and_cyclic_policies(base, cyclic, memory):
    assert issubclass(memory, cyclic) and issubclass(cyclic, base)
    assert set(vars(memory())) - set(vars(cyclic())) == {"max_"+k for k in MEMORY_OPTIONS}
    for name in MEMORY_OPTIONS:
        option = "max_"+name
        assert getattr(memory(), option) == getattr(MemoryPairLimits(), option.replace("memory_", ""))
        assert getattr(memory(**{option: 0}), option) == 0
        for value in (-1, True, 1.5):
            with pytest.raises(ValueError):
                memory(**{option: value})
    for kind in ("memory_pair", "cyclic_chart"):
        nodes = [SimpleNamespace(result_type=kind), SimpleNamespace(result_type="memory_pair")]
        program = SimpleNamespace(nodes=nodes)
        original = base(max_rank_steps=7)
        expanded = memory_policy(program, cyclic_policy(program, original, cyclic), memory)
        assert type(expanded) is memory and expanded.max_rank_steps == 7
        special = memory(max_memory_trials=0, max_cyclic_orbit_steps=3)
        assert memory_policy(program, cyclic_policy(program, special, cyclic), memory) is special
        inherited = cyclic(max_cyclic_orbit_steps=4)
        assert memory_policy(program, inherited, memory).max_cyclic_orbit_steps == 4


def test_memory_and_reader_quotas_accumulate_independently_and_preserve_prior_charges():
    ledger = Ledger(MemoryExecutionLimits(**{"max_"+k: 3 for k in MEMORY_COUNTERS}))
    reader = _Reader(MemoryInspectionLimits(**{"max_"+k: 1 for k in MEMORY_COUNTERS}))
    assert set(ledger.used) & set(MEMORY_OPTIONS) == set(MEMORY_COUNTERS)
    assert set(reader.summary()) & set(MEMORY_OPTIONS) == set(MEMORY_COUNTERS)
    for key in MEMORY_COUNTERS:
        ledger.charge(key, 1)
        reader.charge(key, 1)
        ledger.charge(key, 2)
        assert ledger.remaining(key) == reader.remaining(key) == 0
        with pytest.raises(BudgetExceeded):
            ledger.charge(key, 1)
        with pytest.raises(InspectionQuota):
            reader.charge(key, 1)
        assert ledger.record()["used"][key] == 3 and reader.summary()[key] == 1
    assert ledger.used["validation_work"] == reader.summary()["validation_work"] == 0
    assert all(ledger.used[k] == reader.summary()[k] == 0 for k in CYCLIC_COUNTERS)


def test_per_node_peaks_retain_largest_request_even_on_refusal():
    peaks = set(MEMORY_OPTIONS) - set(MEMORY_COUNTERS)
    ledger = Ledger(MemoryExecutionLimits(**{"max_"+k: 2 for k in peaks}))
    assert set(ledger.peak_requested) & set(MEMORY_OPTIONS) == peaks
    for key in peaks:
        ledger.bound(key, 2)
        ledger.bound(key, 1)
        assert ledger.peak_requested[key] == 2
        with pytest.raises(BudgetExceeded) as exc:
            ledger.bound(key, 3)
        assert exc.value.detail == {"resource": key, "requested": 3, "available": 2}
        assert ledger.record()["peak_requested"][key] == 3


@pytest.mark.parametrize("symbolic", [False, True])
def test_ordinary_programs_retain_their_policy_and_record_shapes(symbolic):
    if symbolic:
        path = Path(__file__).parents[2] / "examples" / "constructions" / "shift_orbits_15.json"
        lift = load(path)
        program = Program.from_dict(cyclic_program(lift, certify_cyclic_quotient(lift)["certificate"]))
        expected = CyclicExecutionLimits()
    else:
        program = Program.from_dict({"schema": "qeclang.program.v1", "nodes": [
            {"id": "c", "op": "css.literal", "inputs": [], "params": {"code": {
                "schema": "qeclang.code.v1", "kind": "css", "n": 2, "hx": [[0, 1]], "hz": []}}},
        ], "outputs": ["c"]})
        expected = ExecutionLimits()
    run = execute(program)
    checked = inspect_run(program, run)
    assert run["status"] == "completed" and checked["status"] == "checked" and replay(program, run)
    assert run["ledger"]["limits"] == asdict(expected)
    assert not any(key.startswith("max_memory_") for key in run["ledger"]["limits"])
    for record in (run["ledger"]["used"], run["ledger"]["peak_requested"], checked["reader_usage"],
                   *(step["spent"] for step in run["trace"])):
        assert set(record).isdisjoint(MEMORY_OPTIONS)
    assert "population_performance" not in checked["unverified"] and "memory_replay" not in checked["scope"]
