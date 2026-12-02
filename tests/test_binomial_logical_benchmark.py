from importlib import import_module
from pathlib import Path

import pytest

from qeclang.experiments.study import _candidate


@pytest.mark.parametrize("sector", ("x", "z"))
def test_physical_half_block_join_agrees_with_all_256_masks(sector, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "scripts"))
    oracle = import_module("binomial_logical_oracle")
    order, a, b = 4, (1, 3), (0, 1)
    code = _candidate(a, b, order).lower()
    same, opposite = (code.hx, code.hz) if sector == "x" else (code.hz, code.hx)
    words = range(1 << code.n)
    for primary in words:
        if opposite.matvec(primary) or same.contains(primary):
            continue
        expected = min(w.bit_count() for w in words if not same.matvec(w) and (primary & w).bit_count() % 2)
        actual = oracle.minimum_conjugate(order, a, b, sector, [i for i in range(code.n) if primary & (1 << i)])
        assert actual["weight"] == expected
        assert actual["half_masks"] == 32
