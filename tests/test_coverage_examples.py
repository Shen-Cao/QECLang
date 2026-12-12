"""Check real search prefixes and their local integer price inequalities."""
from importlib import import_module
from pathlib import Path

import pytest

from qeclang.decoding.branch import BranchDecoder
from qeclang.decoding.coverage_certificate import certify_coverage_cut, check_coverage_cut


@pytest.fixture
def examples(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "scripts"))
    return import_module("coverage_proof.examples")


@pytest.mark.parametrize("name,visits,residual,forbidden", [
    ("node", (12, 13, 14, 15, 16, 17), 0x810381000C84880, 0x20000000000000008010000020000020),
    ("child", (12, 583, 584, 585, 588, 589), 0x40000CA8048C0880, 0x20000000000000218900000000A00200),
])
def test_ordered_prefix_has_real_residual_and_sibling_exclusions(examples, name, visits, residual, forbidden):
    checks, syndrome, options = examples.example(name)
    assert checks.shape == (63, 126) and syndrome == residual and syndrome.bit_count() == 12
    assert options["forbidden"] == forbidden and options["remaining"] == 4
    steps = examples.trace(name)
    assert tuple(step.visit for step in steps) == visits
    selected = excluded = 0
    for step, site in zip(steps, (*examples.PATHS[name], None), strict=True):
        assert (step.selected, step.forbidden) == (selected, excluded)
        assert step.remaining + selected.bit_count() == 9
        contribution = sum(((row & selected).bit_count() % 2) << i for i, row in enumerate(checks.rows))
        assert step.residual ^ contribution == 0x2B221C3F04CC08E1
        if site is not None:
            assert not (step.forbidden | step.blocked) >> site & 1
            earlier = step.choices[:step.choices.index(site)]
            selected |= 1 << site
            excluded |= selected | sum(1 << j for j in earlier)


@pytest.mark.parametrize("name,total,paid,capacity", [
    ("small", 144, 0, 48), ("node", 270, 0, 60), ("child", 210, 15, 60),
])
def test_price_cuts_and_unpruned_search_agree(examples, name, total, paid, capacity):
    checks, syndrome, options = examples.example(name)
    child = options["child"]
    certificate = certify_coverage_cut(checks, syndrome, **options)
    assert check_coverage_cut(checks, syndrome, certificate, **options)
    assert certificate["capacity"] == capacity and sum(certificate["prices"]) == total
    bit = 0 if child is None else 1 << child
    assert sum(p for p, row in zip(certificate["prices"], checks.rows, strict=True) if bit & row) == paid
    assert total - paid > (options["remaining"] - int(child is not None)) * capacity
    if child is not None:
        assert child == 68 and total <= options["remaining"] * capacity
        assert certify_coverage_cut(checks, syndrome, **{**options, "child": None}) is None
    decoder = BranchDecoder(checks, max_weight=options["remaining"], bound="packing")
    answer = decoder.decode(syndrome, fixed_mask=options["forbidden"] | bit, fixed_value=bit)
    assert answer.status == "weight_limit"


def test_the_blocked_child_is_skipped_during_backtracking(examples):
    checks, syndrome, options = examples.example("child")
    step = examples.trace("child")[-1]
    visits = examples._visits(checks, examples.SYNDROME, 9)
    assert step.blocked == 1 << options["child"] and step.choices[-1] == options["child"]
    # Earlier siblings all close immediately. The next visit leaves this parent.
    forbidden = step.forbidden
    for offset, site in enumerate(step.choices[:-1]):
        forbidden |= 1 << site
        residual = syndrome ^ checks.matvec(1 << site)
        assert visits[step.visit + offset] == (residual, forbidden, 3, (), 0)
    assert visits[step.visit + len(step.choices) - 1][2] == 4
    with pytest.raises(ArithmeticError, match="pruned child"):
        examples._follow(checks, examples.SYNDROME, 9, (*examples.PATHS["child"], 68))
