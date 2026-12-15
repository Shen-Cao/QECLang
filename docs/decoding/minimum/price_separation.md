# Three corrections that need more than pairwise checks

[Documentation](../../README.md) / [Decoding](../README.md) / [Minimum corrections](README.md)

The [archived price study](redundant.md#archived-study)
left three weight-nine corrections without certificates. For each
one, **no assignment of nonnegative prices on the original checks and
all their pairwise XORs can certify weight nine** by the stated test,
even with a parity witness. Adding triple XORs suffices.

This separation concerns the [minimum-weight price test](correction.md)
and the supplied check generators. Other methods can prove a minimum
without triples. The result completes the 1,095 binary minima returned
by the original bounded packing searches. It says nothing about the
sectors where those searches stopped without an answer.

## Two directions of evidence

Fix a feasible word of weight w. For each violated original or pair
equation D, seek nonnegative integer site charges x whose sum across
D is at least C > 0. Require their total X to be at most (w − 2)C.
The [obstruction checker](../../../src/qeclang/decoding/redundant/obstruction.py)
recomputes the minimum load C over every violated equation, including
all pairs with opposite syndrome labels.

For any nonnegative row prices totalling P, with column loads at most
B, count the price-times-charge incidence sum in two orders.
Summing by rows gives at least CP. Summing by sites gives at most
BX. Therefore P ≤ (w − 2)B, precluding the strict price inequality
even at the stronger parity margin. This conclusion alone leaves
minimality undetermined.

For the other direction, the [producer](../../../src/qeclang/decoding/redundant/producer.py)
looks for positive prices on an enlarged set of violated checks. It
retains up to 2,048 distinct additional masks here, ordered first by
weight and then by lexicographic row indices. For m rows with v
violations, the number of possible combinations before deduplication is

```text
v (m − v) + v binom(m − v, 2) + binom(v, 3).
```

The terms correspond to one violated row in a pair, one in a triple
and three in a triple. The candidate cap is checked before enumeration.
The [compact proof](redundant.md) retains only the additional
rows with positive price and verifies their derivations against the
original ordered matrix.

## A four-site proof entirely in Lean

Take row masks 14, 13, 11, 7 and 3, syndrome mask 15 and candidate
mask 15. The first four rows each miss one site. Placing unit site
charges on sites 2 and 3 gives total X = 2. Every violated original
or pair equation contains at least one charged site, giving C = 1.
This precludes the strict price bound for weight four.

The four triples formed from the first four checks give the four
singleton checks, all violated. Unit row prices give P = 4 and B = 1.
The [Lean fixture](../../../formal/QECLang/PriceSeparation.lean) proves both
the impossibility for all supported integer price assignments and
the attainable minimum of four. Run `python scripts/check_formal.py`
to check the dependencies and concrete fixtures.

## Reproduce the 126-site cases

The three examples use the [distance-ten presentation](../../experiments/order_63/optimum.md)
and the 5% physical error stream at seed 4021031. Each has 63 original
checks. The entries in the two ratio columns are exact. In every row
X/C < 7 < P/B. The parity witness rules out eight, and the submitted
word attains nine.

| Trial | Component | Violated original and pair equations | Site ratio X/C | Row ratio P/B | Retained pairs | Retained triples |
|---:|---|---:|---:|---:|---:|---:|
| 108 | X | 855 | 6,889,894/999,999 | 7,179,792/1,000,001 | 21 | 40 |
| 1,379 | X | 855 | 6,817,863/999,999 | 7,102,343/1,000,002 | 26 | 38 |
| 1,544 | Z | 903 | 6,856,113/999,998 | 7,075,047/1,000,002 | 23 | 41 |

The [driver](../../../scripts/branch_study/separation.py) rebuilds the
problems from the seed, solves them with the original packing policy
and generates six data files in a fresh directory. No archived output
is needed. The optional numeric dependencies supply a linear optimizer
for proposing prices and site charges. The exact checks use integers.

```sh
python -m pip install -e '.[numeric]'
mkdir -p output
export PYTHONPATH=src:scripts
python -m branch_study.separation --output-dir output/separation --lean-project formal \
  > output/separation.json
python -I -S scripts/branch_study/check_separation.py output/separation
```

Omit `--lean-project formal` to skip the three Lean minimum checks.
The last command uses only the standard library. It reconstructs the
matrix rows and sampled component syndromes, enumerates the original
and pair demands, and checks the extended price proofs on the same
words. It reads at most 64 KiB plus one overflow byte per file. Require
`status = verified`. An inconclusive numerical proposal does not
certify either side.

For a single example use the CLI directly.

```sh
code=examples/constructions/cyclic_126_30_10.json
s=0x4006b00a844102bd
e=0x50801800040000004004000400000
qeclang minimum-correction obstruct "$code" --component x --syndrome "$s" \
  --correction "$e" > output/obstruction.json
qeclang minimum-correction check-obstruction "$code" output/obstruction.json \
  --component x --syndrome "$s" --correction "$e"
qeclang minimum-correction certify "$code" --component x --syndrome "$s" \
  --correction "$e" --triple-rows 2048 > output/positive.json
qeclang minimum-correction check "$code" output/positive.json \
  --component x --syndrome "$s" --lean-project formal
```

`--triple-rows` selects the combined pair and triple search and is
mutually exclusive with `--pair-rows`. The original direct attempt
still runs first. `--max-candidates` bounds the combined scan, while
`--max-pairs` applies to the pair-only and obstruction passes.

## Verification scope and cost

The six files totalled 7,228 bytes including newlines in a run of
`e432fe7`. Repeating generation on the same backend reproduced every
file. Other solver versions can propose different valid witnesses.
The three Lean minimum checks took about 36, 40 and 36 seconds
respectively, including incremental project builds and proof generation.
Their generated sources were 287,038, 293,919 and 293,899 bytes.

Lean proves [the general obstruction inequality](../../../formal/QECLang/CoverageDuality.lean)
and verifies all three positive minimum claims on literal matrices via
[row-combination transfer](../../../formal/QECLang/RedundantMinimum.lean).
The 126-site site-charge inequalities were checked in Python, including
by the [isolated reader](../../../scripts/branch_study/check_separation.py).
The correspondence of emitted literals to the original experiment
also relies on the translation. The [mathematical argument](../../../report/sections/decoding/separation.tex)
does not depend on numerical claims of optimality.
