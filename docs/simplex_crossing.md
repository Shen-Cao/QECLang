# Logical decisions over a continuous noise interval

For the [29-qubit example](simplex_posterior.md) with violated X checks
0, 2, 4 and 6, the optimal Z recovery changes class **exactly once**
as the independent flip probability p increases from zero to one half.
The transition satisfies the strict bound

```text
0.1727181697681765 < p* < 0.1727181697681766
```

| Noise range | Maximum posterior labels |
|---|---|
| p = 0 | Observation impossible |
| 0 < p < p* | 5 |
| p = p* | 0 and 5 |
| p* < p < 1/2 | 0 |
| p = 1/2 | All eight labels |

Class 5 contains the unique lightest word. Above the crossing and below
one half, every optimal correction has weight at least four. This is a
decision boundary for one observation. It is unrelated to the asymptotic
threshold of a code family.

## Reproduce it

```sh
mkdir -p output
printf '%s\n' '[0,2,4,6]' > output/reversal.json
qeclang simplex-gap spectrum --m 3 --length 3 output/reversal.json
qeclang simplex-gap crossover --m 3 --length 3 --precision 64 output/reversal.json
python -I -S scripts/simplex_gap/check_crossing.py
```

The [isolated checker](../scripts/simplex_gap/check_crossing.py)
reconstructs the matrix and logical labels without any QECLang imports.
It splits 29 sites into groups of 14 and 15. For every word on the
second group, it looks up all matching words on the first. The complete
fiber contains 131,072 words, 16,384 in each class. The checker also
verifies that the joint kernel of the syndrome and label equations
equals the Z stabilizer space. Its fixed decimal bracket comes from
exact rational substitutions. The CLI uses dyadic bisection and
returns a bracket of width at most 2^(−precision).

## From counts to comparisons

The [spectrum transfer](../src/qeclang/decoding/simplex/spectrum.py)
records the count A(l,w) of weight-w words with logical label l. For a
seed of n variables and b repetition slices, each partial VV assignment
determines all completed CC edges. No intermediate count exceeds 2^(nb).
The integer transfer sets the flip factor to 2^(nb+1) and the stay
factor to one. The base digits of each final integer then give the
counts without carrying between different weights.

For a physical block of length N the joint mass polynomial is
the sum of A(l,w) p^w (1−p)^(N−w) over w. All classes have the same
normalizer. Substitute x = p/(1−2p) and multiply by (1+2x)^N.
The transformed coefficient at degree k is

```text
g(l,k) = sum over w ≤ k of A(l,w) binom(N−w,k−w).
```

The [analysis](../src/qeclang/analysis/posterior_crossing.py) computes
these coefficients by triangular integer additions. Identical vectors
tie throughout the open interval. A coefficientwise larger vector
with at least one strict improvement wins everywhere on it. After
removing dominated groups, one surviving group gives `constant`.

For two surviving groups, orient their difference so its lowest
nonzero coefficient is negative. If all the negative coefficients
precede all positive ones, division by x to the last negative degree
gives a strictly increasing function on x > 0. Its sign changes
exactly once. The result is `single_crossing`, with the root bracket,
two winning sets and their tie at the root. For the example above the
difference is class 0 minus class 5. The negative degrees are 3 through
8, the positive degrees 9 through 26. Class 0 dominates all other
classes except 5. See the [proof](../report/sections/simplex/crossover.tex).

If these tests are insufficient the result is `unresolved`.
No decision regions are reported. Endpoints are evaluated separately.
A concrete example is syndrome 650, supported on [1,3,7,9]. Direct
evaluation gives label 3 at p = 1/10, label 4 at p = 1/4 and a tie
between 1 and 5 at p = 4/9. A single-switch explanation cannot
account for these observations.

## Validation and cost

```sh
PYTHONPATH=src:scripts python -m simplex_gap.crossing_benchmark > output/crossovers.json
```

At `d7fa253` a separate [physical column convolution](../scripts/simplex_gap/posterior_table.py)
with a different integer base matched every weight coefficient computed
by the trellis. The [census](../scripts/simplex_gap/crossing_benchmark.py)
also checked the certified decisions against exact rational evaluations
at p = 1/10, 1/5 and 1/4.

| Physical sites | Syndromes | Constant | One crossing | Unresolved |
|---:|---:|---:|---:|---:|
| 18 | 256 | 256 | 0 | 0 |
| 29 | 4,096 | 3,340 | 722 | 34 |

All 34 open cases have three surviving groups. The census of the
29-site product took about 5.23 process CPU seconds in one run.
The comparison applies to the supplied spectra only. Obtaining
those spectra from a physical system is a separate calculation.

The CLI enforces product site, degree, state and payload caps. Its
work budget covers the transfer plus the polynomial comparison. Each
stage has a separate payload peak. The integer encoding can be much
larger than fixed-probability evaluation. At m = 4 and b = 8 the
spectrum payload estimate is 1,592,147,361 bits before Python overhead,
above the default allowance. Use `posterior` for a single rational
channel when the complete spectra are unaffordable.
