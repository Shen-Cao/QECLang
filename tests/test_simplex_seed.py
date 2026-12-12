import pytest

from qeclang.constructions import simplex
from qeclang.decoding.simplex import seed


def _support(word):
    return [i for i in range(word.bit_length()) if (word >> i) & 1]


@pytest.mark.parametrize("m", [2, 3, 4])
def test_all_syndromes_and_labels_against_physical_words(m):
    checks = simplex.simplex_check(m)
    n = checks.ncols
    # The power-of-two coordinates of a physical word directly identify
    # its evaluation label when those coordinates of the offset are zero.
    physical = [[None] * (1 << m) for _ in range(1 << checks.nrows)]
    for word in range(1 << n):
        target = checks.matvec(word)
        label = sum(((word >> ((1 << i)-1)) & 1) << i for i in range(m))
        assert physical[target][label] is None
        physical[target][label] = word
    for target, words in enumerate(physical):
        costs = [w.bit_count() for w in words]
        minimum = min(costs)
        labels = [a for a, cost in enumerate(costs) if cost == minimum]
        syndrome = _support(target)
        offset = seed.solve_offset(m, tuple(syndrome))
        assert type(offset) is bytearray and len(offset) == n
        assert list(offset) == [(words[0] >> i) & 1 for i in range(n)]
        assert seed.decode_simplex_seed(m, syndrome) == dict(
            schema="qeclang.simplex_seed_decode.v1", status="exact",
            m=m, n=n, offset_support=_support(words[0]), costs=costs,
            minimum_weight=minimum, minimizing_labels=labels,
            correction=_support(words[labels[0]]), multiplicity=len(labels))


@pytest.mark.parametrize("m", [2, 3, 4, 6, 9])
def test_all_violated_and_empty_targets_have_different_origins(m):
    n = (1 << m)-1
    full = seed.decode_simplex_seed(m, tuple(range(n-m)))
    assert full["costs"] == [n//2]*n + [n]
    assert full["multiplicity"] == n and full["minimizing_labels"] == list(range(n))
    assert full["correction"] == full["offset_support"] == [j for j in range(n) if (j+1).bit_count() % 2 == 0]
    zero = seed.decode_simplex_seed(m, [])
    assert zero["costs"] == [0] + [(n+1)//2]*n
    assert zero["minimizing_labels"] == [0] and zero["correction"] == zero["offset_support"] == []


def forbidden(*args, **kwargs):
    raise AssertionError("unexpected allocation or packing")


def test_streaming_path_solver_without_sparse_or_packed_matrix(monkeypatch):
    for name in ("BinaryMatrix", "simplex_check", "simplex_supports"):
        monkeypatch.setattr(simplex, name, forbidden)
    m = 16
    n = (1 << m)-1
    target = list(range(2, n-m, 17))
    result = seed.decode_simplex_seed(m, target)
    assert len(result["correction"]) == result["minimum_weight"]
    assert result["costs"][0] == len(result["offset_support"])
    for support in (result["offset_support"], result["correction"]):
        bits = bytearray(n)
        for j in support:
            bits[j] = 1
        assert [i for i, (a, b, c) in enumerate(simplex._triples(m)) if bits[a] ^ bits[b] ^ bits[c]] == target
    assert not set(result["offset_support"]).intersection((1 << i)-1 for i in range(m))


def test_caps_apply_before_offset_allocation(monkeypatch):
    m = 5
    states = 1 << m
    n = states-1
    policy = dict(max_sites=n, max_states=states, max_work=2*n+(m+2)*states)
    assert len(seed.decode_simplex_seed(m, [0], **policy)["costs"]) == states
    monkeypatch.setattr(seed, "bytearray", forbidden, raising=False)
    monkeypatch.setattr(seed, "_triples", forbidden)
    for name, limit in policy.items():
        for bad in (limit-1, True, -1, 2**63):
            with pytest.raises(ValueError):
                seed.decode_simplex_seed(m, [0], **(policy | {name: bad}))
    for bad in (True, -1, 0, 1, 3.0, 1 << 100):
        with pytest.raises(ValueError):
            seed.solve_offset(bad, [])
    with pytest.raises(ValueError, match="max_sites"):
        seed.solve_offset(m, [], max_sites=n-1)


def test_strict_support_rejection_before_path_traversal(monkeypatch):
    monkeypatch.setattr(seed, "bytearray", forbidden, raising=False)
    monkeypatch.setattr(seed, "_triples", forbidden)
    for malformed in (0, None, "0", b"0", range(3), {0}, [True], [1.0], [-1], [4], [2, 2], (2, 0), [0]*5):
        for solve in (seed.solve_offset, seed.decode_simplex_seed):
            with pytest.raises(ValueError):
                solve(3, malformed)
