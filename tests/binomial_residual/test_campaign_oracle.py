from importlib import import_module
from pathlib import Path

import pytest


@pytest.fixture
def protocol(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[2] / "scripts"))
    return import_module("binomial.residual_protocol")


def test_physical_pairings_distinguish_components_with_the_same_winding(protocol):
    ref = protocol.subject((4, 4), (2, 0), (0, 1), True)["oracle"]
    a, b = (f["z"][0] for f in ref["frames"])
    data = ref["data"]
    shifted = protocol.oracle.walk(data, "z", data["q"], ref["basis"][0])
    assert protocol.oracle.physical_facts(ref, 0, a ^ shifted)["classification"] == "stabilizer"
    across = protocol.oracle.physical_facts(ref, 0, a ^ b, check_frame=True)
    assert across["logical_components"] == [{"component": i, "x": [0, 0], "z": [1, 0]} for i in range(2)]


def test_literal_skew_period_basis_and_y_weight(protocol):
    ref = protocol.subject((5,), (1,), (2,), True)["oracle"]
    assert ref["basis"] == [[5, 0], [2, 1]]
    y = protocol.oracle.physical_facts(ref, 1, 1)
    assert y["weight"] == 1 and y["classification"] == "detectable" and y["logical_components"] is None
