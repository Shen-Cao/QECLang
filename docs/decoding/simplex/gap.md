# A gap that survives every redundant parity check

[Documentation](../../README.md) / [Decoding](../README.md) / [Simplex–repetition](README.md)

The [pair and triple examples](../minimum/price_separation.md) show that more
check equations can improve a price bound. They also raise a natural
question. Can all possible XOR equations together prove every minimum?

**No.** For a specific syndrome of the sparse simplex–repetition family
below, the lightest binary correction weighs (n − 1)/2, while the
strongest fractional price bound is exactly n/3. Even imposing the
full single-check parity polytopes for every redundant equation gives
the same fractional optimum. Here n = 2^m − 1 is the classical seed
length. The quantum length is denoted by N.

For instance, at m = 4 the default code is `[[197,4,8]]`. Its selected
syndrome has 15 weight-seven corrections in 15 distinct logical
classes. The fractional optimum is five.

The [projection decoder](projection.md) computes this minimum from
the syndrome and also handles arbitrary single-slice inputs.

## Inspect a correction

```sh
mkdir -p output
qeclang simplex-gap profile --m 4
qeclang simplex-gap word --m 4 --label 1 > output/simplex-word.json
qeclang simplex-gap classify --m 4 output/simplex-word.json
echo '[0,8]' > output/check-indices.json
qeclang simplex-gap mix --m 4 output/check-indices.json
```

The default repetition length is b = 2^(m − 1). Override it with
`--length` consistently on every command. The profile uses integer
formulas, with rational results as reduced [numerator, denominator]
pairs. The physical commands take a separate `--max-sites` limit.

* `word` returns a Z support, its X-check syndrome support and a class
  label. The support indices are zero-based.
* `classify` accepts this record or a sorted list of Z sites. It checks
  the entire ordered syndrome and computes the logical class by summing
  the repetition slices. A different syndrome is rejected.
* `mix` takes sorted indices of original X checks to XOR. It reports the
  restriction to the first repetition slice using **one-based** nonzero
  vector labels, the combined right-hand side and the mixture of local
  assignments. For [0,8] the slice labels are [1,3,4,6] and the parity
  is even.

## Family and distances

The [path construction](../../../report/sections/simplex/paths.tex) selects
n − m independent triples of binary labels with XOR zero. Their parity
check A has row weight three and column weight at most five. The
kernel consists of the evaluations of all linear functionals on
nonzero m-bit vectors. Every nonzero evaluation has weight D = 2^(m − 1).

With the open repetition matrix B, use the [hypergraph
product](https://arxiv.org/abs/0903.0566) in VV, CC order. Both check
matrices have full row rank. The product has

```text
N = nb + (n − m)(b − 1)
k = m
d_X = b, d_Z = D
maximum check weight ≤ 7, maximum total qubit degree ≤ 7
```

The default b = D gives growing distance and vanishing rate.
[He et al., Appendix B](https://arxiv.org/pdf/2607.12948#page=12)
study the simplex–repetition product with the entire set of lines,
which carries a large permutation action. Selecting an independent
path basis changes the physical product and its generator symmetries.
No logical gate or priority claim follows here.

## Why the bounds meet at n/3

Specify the syndrome with ones only on the zeroth repetition copy of
each simplex check. Summing the b VV slices of a feasible correction
eliminates the CC contribution because every row of B has even weight.
The projected word must be a complement of a simplex word. Its weight
is at least D − 1. Each nonzero linear functional gives a minimum word
by placing that complement on slice zero alone. No other slice can
contain a nonzero simplex word at this weight. The n minima have distinct
logical labels. Label zero is the remaining class and has minimum n.
Equal minimum weights alone do not determine total logical probabilities.

Every nonempty restriction of a combined X check to slice zero has at
least three sites, since its labels XOR to zero. Its syndrome bit is the
parity of this slice size t. Place fractional weight 1/3 on each VV site
of slice zero and zero elsewhere. This costs n/3 and covers every
violated combination. It also obeys each local parity polytope.

* For t even, mix all ones on that restriction with probability 1/3
  and all zeros otherwise. The empty restriction is deterministic.
* For t odd, use all ones with probability (t − 3)/(3(t − 1)) and a
  uniformly random singleton otherwise.

All off-slice coordinates remain zero in these local distributions.
The marginals are shared across checks. A global distribution on
feasible integral corrections with these marginals would contradict the
integer lower bound when m ≥ 3.

Conversely, each of the n(n − 1)/6 projective lines is a sum of seed
checks. Repeating the sum across the repetition coordinate cancels all
CC sites and produces a violated row supported on the line in every
slice. Giving these rows unit price loads each VV site (n − 1)/2 times.
The resulting ratio is n/3, proving optimality of both relaxations.
The [full proof](../../../report/sections/simplex/gap.tex) also rules out the
parity shortcut at m ≥ 4. The additive gap (n − 3)/6 grows on the order
of the square root of N at the default length.

For background see [Feldman, Wainwright and Karger on LP
decoding](https://doi.org/10.1109/TIT.2004.842696) and
[Kashyap, Section 6](https://arxiv.org/pdf/cs/0611028#page=25) on
geometric perfection. The claim here specifies a particular syndrome
and Hamming objective. Stronger multi-check constraints and exact
decoding methods can use more information.

## Reproduce the validation

```sh
mkdir -p output
PYTHONPATH=src:scripts python -m simplex_gap.benchmark > output/simplex-gap.jsonl
```

The [campaign](../../../scripts/simplex_gap/benchmark.py) at `bb19cc3`
passed the following checks.

* The [finite oracle](../../../scripts/simplex_gap/oracle.py) matched all six
  products for m = 2, 3, 4 and b = 2, 3. At m = 4, b = 3 it enumerated
  the projected kernel and all lifts at the lower bound. At the other
  five points it scanned the full Z kernel. The X distance came from
  kernel enumeration or increasing physical weight layers. Every
  projected parity mixture was checked with rational arithmetic.
* The [line checker](../../../src/qeclang/analysis/simplex_lines.py)
  reconstructed every charged row from the actual physical X checks
  for m = 2 through 6 at the default lengths. At m = 6 this involved
  651 lines, 378,272 physical row XORs and 1,867,718 incidence visits.
* The [sparse constructor](../../../src/qeclang/constructions/simplex_product.py)
  materialized products through m = 9 and checked the syndrome of a
  minimum word. Classifying that word and a stabilizer translate gave
  the same label. The table shows selected materializations. Distances
  in this table follow from the family proof.

| m | N | k | d | Minimum | Fractional optimum | Total incidences | Max check / degree |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 4 | 197 | 4 | 8 | 7 | 5 | 859 | 6 / 6 |
| 5 | 886 | 5 | 16 | 15 | 31/3 | 4,128 | 7 / 7 |
| 6 | 3,783 | 6 | 32 | 31 | 21 | 18,213 | 7 / 7 |
| 7 | 15,688 | 7 | 64 | 63 | 127/3 | 76,842 | 7 / 7 |
| 8 | 64,009 | 8 | 128 | 127 | 85 | 316,463 | 7 / 7 |
| 9 | 258,826 | 9 | 256 | 255 | 511/3 | 1,286,196 | 7 / 7 |

The [symbolic profile](../../../src/qeclang/analysis/simplex_gap.py)
was also evaluated at m = 16, 32, 64, 256 and 1,024. The last case
computes a 2,048-bit integer for N without constructing a single check.
These formula evaluations do not constitute independent physical
checks at those lengths.
