from copy import deepcopy
import importlib.util
from pathlib import Path

import pytest

from qeclang.catalog.affine_relation import affine_metric_relation
from qeclang.constructions.cyclic_affine import AffineLimits, canonical_cyclic
from qeclang.experiments.study import _candidate


@pytest.fixture
def campaign(monkeypatch):
    directory = Path(__file__).parents[1] / "scripts"
    monkeypatch.syspath_prepend(str(directory))
    spec = importlib.util.spec_from_file_location("cyclic_orbits_benchmark", directory / "benchmark_cyclic_orbits.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_small_action_oracle_includes_only_units_and_matches_transformed_seeds(campaign):
    source = _candidate((0, 2), (0, 1), 4)
    target = _candidate((1, 3), (1, 2), 4)
    first, second = campaign.brute_orbit(source), campaign.brute_orbit(target)
    assert first == second
    assert first["actions"] == 32  # phi(4) * 4 * 4; nonunit multipliers are excluded.
    assert canonical_cyclic(source)["canonical_supports"] == first["canonical_supports"]


def test_independent_physical_check_rejects_forged_coefficients(campaign):
    source = _candidate((0, 1), (0, 2), 5)
    target = _candidate((1, 3), (2, 3), 5)
    relation = affine_metric_relation(source, target, {"unit": 2, "shift_a": 1, "shift_b": 3})
    physical, destination = source.lower(), target.lower()
    assert campaign.physical_check(physical, destination, relation)
    altered = deepcopy(relation)
    altered["maps"]["x_forward"][0] = []
    with pytest.raises(ValueError):
        campaign.physical_check(physical, destination, altered)


def test_assessment_acceptance_requires_oracle_compatibility(campaign):
    oracle = {"source": "0" * 64, "n": 6, "k": 2, "rank_x": 2, "rank_z": 2,
              "sectors": {s: {"distance": 2} for s in ("x", "z")}}
    interval = {"status": "exact", "lower_bound": 2, "upper_bound": 2}
    value = {**{key: value for key, value in oracle.items() if key != "sectors"},
             "sectors": {s: {"interval": interval.copy()} for s in ("x", "z")},
             "pauli": interval.copy(), "inspection": {"status": "checked"}}
    assert campaign.assessment_check(value, oracle)["status"] == "compatible"
    value["pauli"].update(lower_bound=3, upper_bound=3)
    with pytest.raises(ValueError, match="oracle"):
        campaign.assessment_check(value, oracle)


def test_failed_stage_retains_duration_and_error(campaign):
    row = {}
    def fail():
        raise ValueError("controlled failure")
    with pytest.raises(ValueError) as failure:
        campaign.timed(row, "physical_export", fail)
    campaign.error(row, failure.value)
    assert row["status"] == "failed" and row["error"]["reason"] == "controlled failure"
    assert row["nanoseconds"]["physical_export"] >= 0


def test_capped_normalization_releases_no_partial_orbit_key():
    result = canonical_cyclic(_candidate((0, 1), (0, 1), 3), limits=AffineLimits(max_steps=0))
    assert result["status"] == "unresolved"
    assert result["canonical_key"] is None and result["action"] is None
