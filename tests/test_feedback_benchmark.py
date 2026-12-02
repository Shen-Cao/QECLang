from importlib import import_module
from pathlib import Path

import pytest

from qeclang.constructions.records import to_dict
from qeclang.experiments.study import _candidate


@pytest.fixture
def oracle(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "scripts"))
    return import_module("feedback_oracle")


def test_interrupted_physical_layer_retains_an_independently_verified_upper(oracle):
    manifest = to_dict(_candidate([0, 1], [0, 4], 13))
    result = oracle.literal_distance(manifest, candidate_limit=27)
    assert result["pauli"] == [2, 13] and result["k"] == 2
    for part in result["sectors"].values():
        assert (part["candidates"], part["status"], part["witness"]) == (27, "candidate_limit", hex((1 << 13) - 1))
    full = oracle.literal_distance(manifest)
    assert full["pauli"] == [4, 4] and all(s["status"] == "exact" for s in full["sectors"].values())


def test_holdout_oracle_admission_rejects_noncanonical_or_wrong_term_inputs(oracle):
    bad = to_dict(_candidate([0, 1, 2], [0, 2], 19))
    with pytest.raises(ValueError, match="two in-range exponents"):
        oracle.literal_distance(bad)
