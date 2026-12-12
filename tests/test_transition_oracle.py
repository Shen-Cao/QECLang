from importlib import import_module
from pathlib import Path
from random import Random

import pytest

from qeclang.constructions.simplex_product import simplex_repetition


@pytest.fixture
def reference(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "scripts"))
    return import_module("simplex_gap.transition_oracle")


def _label(word, m, length):
    block = (1 << length)-1
    return sum((((word >> (((1 << i)-1)*length)) & block).bit_count() % 2) << i for i in range(m))


@pytest.mark.parametrize(("m", "length"), [(2, 2), (2, 3), (2, 4), (3, 2)])
def test_every_syndrome_against_all_physical_words(reference, m, length):
    code = simplex_repetition(m, length).to_packed()
    minima = [[] for _ in range(1 << code.hx.nrows)]
    for word in range(1 << code.n):
        best = minima[code.hx.matvec(word)]
        if best and word.bit_count() < best[0].bit_count():
            best.clear()
        if not best or word.bit_count() == best[0].bit_count():
            best.append(word)
    # The quotient characterizes differences modulo Z stabilizers
    # independently of the power-of-two coordinate labels.
    quotient = code.hz.nullspace()
    for mask, best in enumerate(minima):
        support = [i for i in range(mask.bit_length()) if (mask >> i) & 1]
        result = reference.transition_oracle(m, support, length)
        assert result["minimum_weight"] == best[0].bit_count()
        assert result["multiplicity"] == len(best)
        assert result["logical_classes"] == len({quotient.matvec(word) for word in best})
        assert result["optimal_labels"] == sorted({_label(word, m, length) for word in best})


def test_distinct_paths_can_share_a_logical_label(reference):
    # Nine choices of one point on each violated slice and one connecting CC path.
    assert reference.transition_oracle(2, (0, 2), 4) == dict(
        minimum_weight=2, multiplicity=10, logical_classes=4, optimal_labels=[0, 1, 2, 3],
        words=8, transitions=12)
    assert reference.transition_oracle(3, []) == reference.transition_oracle(3, [], 4)


@pytest.mark.parametrize(("m", "length"), [(3, 128), (4, 2), (4, 3), (4, 8)])
def test_fast_solver_agrees_with_full_transfer(reference, m, length):
    from qeclang.decoding.simplex import decode_simplex_trellis

    n = (1 << m)-1
    states = 1 << (n-m)
    transitions = 2*states + (length-2)*states**2
    rng = Random(m+length)
    if m == 3:
        support = list(range(0, 2*length, 2))
    else:
        support = [i for i in range((n-m)*length) if rng.randrange(2)]
    exhaustive = reference.transition_oracle(m, support, length, max_words=1 << n, max_transitions=transitions)
    fast = decode_simplex_trellis(m, support, length)
    assert (exhaustive["words"], exhaustive["transitions"]) == (1 << n, transitions)
    if m == 3:
        assert exhaustive["multiplicity"] > 2**128
    for key in ("minimum_weight", "multiplicity", "logical_classes", "optimal_labels"):
        assert fast[key] == exhaustive[key]


def test_resource_and_support_checks_precede_enumeration(reference, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("admission failure reached exponential work")

    monkeypatch.setattr(reference, "simplex_check", forbidden)
    oracle = reference.transition_oracle
    for m, length in ((True, 2), (2.0, 3), (3, 2.0), (2, 1), (1 << 100, 2), (3, 1 << 100)):
        with pytest.raises(ValueError):
            oracle(m, [], length)
    for malformed in (0, None, range(2), [False], [1.0], [1, 0], [1, 1], [-1], [8], [0]*9):
        with pytest.raises(ValueError):
            oracle(3, malformed, 2)
    for name, required in (("max_words", 32768), ("max_transitions", 25_169_920)):
        for invalid in (True, -1, 0, 1.0, 2**63, required-1):
            with pytest.raises(ValueError, match=name):
                oracle(4, [], **{name: invalid})
