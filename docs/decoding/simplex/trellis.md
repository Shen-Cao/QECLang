# Exact mixed-slice decoding on an open chain

[Documentation](../../README.md) / [Decoding](../README.md) / [Simplex–repetition](README.md)

The [projection method](projection.md) can leave a weight interval
or an unknown tie count. The exact trellis resolves both when the
simplex matrix has few enough independent check rows. It minimizes
the Hamming weight of a binary Z correction and counts **physical
minimizers and distinct logical classes** separately.

```sh
mkdir -p output
printf '%s\n' '[0,2]' > output/mixed.json
qeclang simplex-gap decode --m 2 --length 3 --method trellis output/mixed.json
```

This 11-qubit example has a minimum of two, ten physical minimizers
and four optimal logical labels. The returned correction occupies
sites 9 and 10. The two CC edges account for both endpoint violations.
Physical ties need not represent different logical recoveries.

## Selecting a method

| `--method` | Behavior |
|---|---|
| `projection` | Default. Return a feasible word and bounds, with exact weights and counts when established. |
| `trellis` | Run the exact solver or report a budget refusal. |
| `auto` | Run projection first. If counts are missing, try the trellis using the remaining work allowance. |

Automatic mode reports `trellis_status` as `unneeded`, `completed` or
`budget_exhausted`. A trellis refusal preserves the original projection,
including its correction, limits on the weight and any unknown counts.
The reason is in `trellis_reason`. If projection itself is refused,
automatic mode stops. The two stages can also be called separately.

```python
from qeclang.decoding.simplex import decode_simplex, decode_simplex_trellis

exact = decode_simplex_trellis(2, [0, 2], 3)
assert exact["optimal_labels"] == [0, 1, 2, 3]
limited = decode_simplex(5, [0, 2], method="auto")
assert limited["trellis_status"] == "budget_exhausted"
assert (limited["lower_bound"], limited["upper_bound"]) == (1, 2)
```

## The transition rule

Let A be the simplex seed matrix with n = 2^m − 1 columns and r = n − m
rows. For repetition length b, write u(j) for the VV word on slice j,
y(j) for the CC mask on the next edge and s(j) for the measured
syndrome slice. Both boundary masks are zero. The local equations are

```text
A u(j) XOR y(j−1) XOR y(j) = s(j).
```

The array F is indexed by the incoming r-bit edge mask. At entry
only the empty mask is reachable. During a slice, selecting site i
adds column A(i) to the current partial syndrome. Each new array
compares two disjoint path sets, skipping and taking that site.

```text
next(t) = min(F(t), 1 + F(t XOR A(i)))
```

After processing all n sites, XOR the partial syndrome with s(j)
to determine the outgoing edge and pay its Hamming weight. On the
last slice only the prescribed zero edge is permitted. This yields
all feasible paths without forming a quadratic transition table.

The [solver](../../../src/qeclang/decoding/simplex/trellis.py) retains one
representative in slice order at each minimum. On a tie the path
counts add and the logical-label sets are unioned. Each label is the
projection onto power-of-two simplex coordinates across all slices.
Taking one such site permutes the label set by flipping the associated
bit. The representative favors skipping the current site on equal
cost. The final correction is returned in the original VV, CC order
and checked against all measured equations. See the
[derivation](../../../report/sections/simplex/trellis.tex).

## Budgets

The state count S = 2^r grows rapidly with m. It is 16 at m = 3,
2,048 at m = 4 and 67,108,864 at m = 5. The solver checks the state
ceiling before attempting this allocation. Its deterministic work
proxy is b(n + 1)S, including one reserved edge scan per slice.

For N physical sites, each of two layers reserves S cells. Each
cell includes an N-bit example path, a weight field, a bounded count
and 2^m label bits. `--max-bits` also covers packed seed columns, slice
syndromes and label permutation masks. This is a payload proxy.
Python object overhead, big-integer arithmetic and final output
handling have additional costs. The site cap bounds input scans and
support reconstruction. Counts are exact integers. If any intermediate
minimum count exceeds `--max-count-bits`, the trellis stops without
publishing a partial count. The supported maximum is 4,096 bits.

## Independent checks

```sh
PYTHONPATH=src:scripts python -m simplex_gap.trellis_benchmark > output/trellis.jsonl
```

The [physical oracle](../../../scripts/simplex_gap/projection_oracle.py)
checked all 284 syndromes on four small products. It verified the
exact weight, physical count and full set of logical labels, including
all 85 weights and 185 counts left open by projection.

A [second implementation](../../../scripts/simplex_gap/transition_oracle.py)
enumerates every seed word to tabulate syndrome minima, then explicitly
compares incoming and outgoing edges. The campaign at `03188ed` matched
all five selected results, including three mixed-slice samples from the
earlier 197-site benchmark.

| m | b | Projection | Minimum | Physical ties | Optimal labels | Trellis CPU ms | Reference CPU ms |
|---:|---:|---:|---:|---:|---|---:|---:|
| 2 | 3 | [1, 2] | 2 | 10 | 0, 1, 2, 3 | 0.061 | 0.106 |
| 3 | 128 | [43, 128] | 128 | > 2¹²⁸ | 0, 2, 5, 7 | 3.234 | 7.112 |
| 4 | 8 | [6, 21] | 13 | 14 | 5 | 44.862 | 1,442.059 |
| 4 | 8 | [6, 15] | 10 | 2 | 15 | 34.342 | 1,349.308 |
| 4 | 8 | [5, 17] | 10 | 2 | 0 | 26.693 | 1,338.867 |

Each 197-site call reserves 262,144 trellis updates. The reference
visits 32,768 seed words and 25,169,920 edge transitions. Times are
single process CPU observations with setup, excluding separate
physical verification. Costs of individual operations differ between
the methods. Minimum-weight counts do not include heavier stabilizer
translates and therefore do not determine posterior probabilities.
The [exact posterior decoder](posterior.md) includes those
translates under independent Z noise.
