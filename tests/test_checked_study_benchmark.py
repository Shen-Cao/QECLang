from importlib import import_module
from pathlib import Path

import pytest

from qeclang.constructions.records import to_dict
from qeclang.experiments.study import _candidate


@pytest.fixture
def oracle(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "scripts"))
    return import_module("checked_study_oracle")


def test_oracle_distinguishes_interrupted_layer_from_exact_distance(oracle):
    spec = to_dict(_candidate([0, 1], [0, 2], 5))
    partial = oracle.finite_distance(spec, max_candidates=11)
    assert {(s["status"], s["lower"], s["upper"]) for s in partial["sectors"].values()} == {
        ("candidate_limit", 2, None)}
    full = oracle.finite_distance(spec)
    assert (full["k"], full["rank"]) == (2, {"x": 4, "z": 4})
    assert {s["upper"] for s in full["sectors"].values()} == {3}
    score = {"k": 2, "status": "scored", "pauli": {"lower_bound": 3, "upper_bound": 3},
             "objective": [2, 3, -4, -4]}
    assert oracle.check_score(score, partial) == "oracle_incomplete"
    assert oracle.check_score(score, full) == "exact_oracle"
    score.update(pauli={"lower_bound": 4, "upper_bound": 4}, objective=[2, 4, -4, -4])
    with pytest.raises(ValueError, match="contradicts"):
        oracle.check_score(score, full)


def test_literal_affine_minimum_requires_one_shared_multiplier(oracle):
    seeds = [[0, 1], [0, 3]]
    transformed = [sorted((2*i + shift) % 11 for i in support) for support, shift in zip(seeds, (4, 7))]
    assert oracle.affine_minimum(11, seeds) == oracle.affine_minimum(11, transformed)
    assert oracle.affine_minimum(11, seeds) != oracle.affine_minimum(11, [[0, 1], [0, 1]])
