"""Independent physical check of the order-27 example and its weight-nine upper."""
from pathlib import Path

from qeclang.constructions.records import load
from qeclang.experiments.cyclic_portfolio import (
    CyclicPortfolioLimits, PhysicalLimits, certify_cyclic_portfolio, check_cyclic_portfolio,
)


def test_order_27_physical_upper_and_complete_lower():
    source = Path(__file__).parents[2] / "examples" / "constructions" / "cyclic_27_weight_four.json"
    lift = load(source)
    code = lift.lower()
    assert (code.n, code.hx.rank(), code.hz.rank()) == (54, 26, 26)
    z = sum(1 << site for site in (1, 2, 4, 8, 14, 24, 30, 32, 46))
    x = ((1 << 27) - 1) << 27
    assert z.bit_count() == 9 and (x & z).bit_count() == 3
    assert all((row & z).bit_count() % 2 == 0 for row in code.hx.rows)
    assert all((row & x).bit_count() == 4 for row in code.hz.rows)
    limits = CyclicPortfolioLimits(max_steps=4_000_000, physical=PhysicalLimits(seed=99991))
    row = certify_cyclic_portfolio(lift, limits=limits)
    verified = check_cyclic_portfolio(lift, row)
    assert verified["status"] == "checked"
    assert (verified["n"], verified["k"], verified["distance"]) == (54, 2, 9)
