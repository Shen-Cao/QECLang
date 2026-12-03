from importlib import import_module
from math import comb
from pathlib import Path

from qeclang.constructions.cyclic_components import admit_cyclic_components, factor_cyclic_components
from qeclang.experiments.study import _candidate


def test_literal_labels_and_physical_ranks_through_wrapping_offsets(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[2] / "scripts"))
    oracle = import_module("cyclic_components.physical")
    a, b = (1, 3), (0, 2)
    lift = _candidate(a, b, 4)
    relation = admit_cyclic_components(lift, factor_cyclic_components(lift)["certificate"])
    assert relation.copies == 2
    mapped = oracle.check_rows(relation, a, b, full=True)
    assert (mapped["individually_checked_labels"], mapped["checked_generator_rows"]) == (16, 8)
    reference = oracle.finite(lift, relation, a, b)
    assert (reference["parent_k"], reference["child_k"]) == (4, 2)
    assert reference["parent"]["z"]["lower"] == reference["child"]["z"]["upper"] == 2


def test_complete_physical_word_oracle_counts_nonlogical_sources(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[2] / "scripts"))
    oracle = import_module("cyclic_components.physical")
    for seed, expected_k in (((), 10), ((1,), 0)):
        code = _candidate(seed, (), 5).lower()
        ref = oracle.exact_small(code)
        assert code.k == expected_k
        assert all(row["words"] == sum(comb(10, w) for w in range(11)) for row in ref.values())
        assert all(row["lower"] == row["upper"] == (1 if code.k else None) for row in ref.values())
