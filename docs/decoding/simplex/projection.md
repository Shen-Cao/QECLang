# Structured decoding by projection and Walsh transform

[Documentation](../../README.md) / [Decoding](../README.md) / [Simplex–repetition](README.md)

The [fractional gap](gap.md) has a direct solution using the
seed structure. On a simplex–repetition product, **every syndrome
supported on one repetition slice** admits an exact minimum Z correction
and a count of all tied physical words and logical classes. The procedure
also returns checked bounds for syndromes on multiple slices.

## Try the 197-site product

```sh
mkdir -p output
printf '%s\n' '[0,8,16,24,32,40,48,56,64,72,80]' > output/first-slice.json
qeclang simplex-gap decode --m 4 output/first-slice.json
```

The input is the support of the X-check syndrome sx. The result gives
minimum weight seven and 15 minimizing words in 15 logical classes.
The selected sites are 16, 32, 40, 64, 72, 88 and 112. The decoder
checks the syndrome using the original sparse row equations. The
fractional bound on the same problem is five.

For a general query, pass a sorted list of zero-based indices or a
JSON object with only an `sx` field containing that list. With
repetition length b, X-check index ib + j is seed check i on slice j.
The default is b = 2^(m − 1).

```sh
printf '%s\n' '[0,2]' > output/mixed.json
qeclang simplex-gap decode --m 2 --length 3 output/mixed.json
printf '%s\n' '[0,1,2,3]' > output/seed.json
qeclang simplex-gap seed --m 3 output/seed.json
```

The mixed example returns an interval [1,2]. Its two-site correction
is feasible and the method leaves weight one open. In this instance
the independent oracle finds minimum two. The seed example lists the
weight of all eight solutions and all seven labels attaining weight
three.

## The transform primitive

Let u be a solution of a binary system and let G contain a basis of
the kernel as rows. Every solution has form u XOR aG. Under additive
costs c, group sites with equal column signature g into a table whose
entry is the sum of c(i) times (−1)^u(i). Its Walsh transform at a is
total cost minus twice the cost of u XOR aG. This follows by summing
the sign of each solution bit.

The [integer transform](../../../src/qeclang/decoding/walsh.py) uses
O(n + k·2^k) arithmetic operations and O(2^k) auxiliary integers for
n variables and k kernel coordinates. The generic solver explicitly
budgets packed elimination and the transform. A large kernel can
make the transform infeasible.

```python
from qeclang.algebra import BinaryMatrix
from qeclang.decoding import decode_affine_syndrome

h = BinaryMatrix((0b101, 0b110), 3)
answer = decode_affine_syndrome(h, 3, costs=[1, 1, 5])
assert answer["correction"] == 3 and answer["minimum_cost"] == 2
```

This example prefers two cheap bits to one costly bit. The solver
returns the first minimizing kernel label and the exact multiplicity.
It reports `inconsistent` if no correction exists. The low-level
`affine_weights` accepts offset bits and integer column signatures
directly. Arbitrary signatures may parameterize the same word more
than once. Only an injective parameterization turns a count of labels
into a count of distinct words.

## Applying it to the product

The [seed decoder](../../../src/qeclang/decoding/simplex/seed.py) uses the
path equations to construct the offset with zero bits at all
power-of-two **labels**. The kernel signatures are 1 through 2^m − 1.
There are only n + 1 table entries for n seed sites. The affine label
of a projected solution is its m-bit restriction to the power-of-two
labels. On the distinguished all-ones seed syndrome this differs from
the complement-based label in `simplex-gap classify` by XOR with
2^m − 1. Both conventions identify the same logical classes.

The [product decoder](../../../src/qeclang/decoding/simplex/product.py)
computes three quantities.

* W is the seed minimum after XORing the syndrome slices. Any physical
  correction projects to a feasible seed word by summing VV slices.
* I is the sum of the separate slice minima. This is the exact optimum
  among corrections with empty CC support.
* h is the total number of violated product checks. With a CC bit, a
  weight-u word can flip at most 3u − 1 checks and projects to at most
  u − 1 occupied sites.

Hence the lower bound is min(I, max(W + 1, ceil((h + 1)/3))). The
decoder compares the independent slice correction with a second lift
that places one projected minimum on a common slice and corrects the
remaining differences on CC edges. It computes the cheapest common
slice by updating the cost of prefix parities as the slice moves.
Both lifts obey the original syndrome.

When I = W, each combination of minimum slice words is optimal.
The projected minimum is smaller than the seed distance. Two different
combinations cannot give the same projection, so the product of slice
multiplicities also counts the distinct logical classes. See the
[proof](../../../report/sections/simplex/decoding.tex).

An `exact` weight can have null multiplicity if the interval closes by
another argument. For `bounded` results the checked correction has
weight `upper_bound`. The projection labels always describe the
projected system, and the returned physical correction has its own
`label`. The site cap covers the product, the state cap applies per
transform, and the work cap accumulates all transforms before execution.

## Validation

```sh
PYTHONPATH=src:scripts python -m simplex_gap.decode_benchmark > output/simplex-decode.jsonl
```

The [oracle](../../../scripts/simplex_gap/projection_oracle.py) enumerated
all physical words and compared all 284 syndromes with the structured
decoder. All 43 single-slice cases, including empty syndromes, had
correct exact weights and counts. The other reported intervals also
contained the true minima.

An [exact chain trellis](trellis.md) subsequently closed all
of these small-system intervals and resolved the unknown tie counts.

| m | b | Sites | Syndromes | Exact weights | Bounds only | Counts known |
|---:|---:|---:|---:|---:|---:|---:|
| 2 | 2 | 7 | 4 | 4 | 0 | 3 |
| 2 | 3 | 11 | 8 | 7 | 1 | 4 |
| 2 | 4 | 15 | 16 | 13 | 3 | 5 |
| 3 | 2 | 18 | 256 | 175 | 81 | 87 |

The [campaign](../../../scripts/simplex_gap/decode_benchmark.py) at
`08fd89c` also checked 28 corrections against separately materialized
sparse products. The table summarizes the distinguished first-slice
case on each shape. Elapsed times include structured decoding and
its own row checks. They exclude separate sparse construction and
external validation and are single observations.

| m | b | Physical sites | Minimum | Tied classes | Walsh work | Milliseconds |
|---:|---:|---:|---:|---:|---:|---:|
| 4 | 8 | 197 | 7 | 15 | 126 | 0.09 |
| 6 | 32 | 3,783 | 31 | 63 | 638 | 0.48 |
| 9 | 256 | 258,826 | 255 | 511 | 6,654 | 28.40 |
| 16 | 2 | 196,589 | 32,767 | 65,535 | 1,310,718 | 198.61 |

Three other single-slice syndromes per shape also closed. All twelve
sampled multi-slice cases retained intervals. The largest seed example
uses a short repetition length and has quantum distance two. A heavy
minimum correction for one syndrome does not imply large code distance.
