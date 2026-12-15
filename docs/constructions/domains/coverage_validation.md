# A complete census of the anchored A2 domain

[Documentation](../../README.md) / [Constructions](../README.md) / [Divisor domains](README.md)

For cyclic order 63, both weights five, anchor zero and divisor `0x7c39`, the [affine cover](coverage.md) certified the distances of all 900 ordered presentations. Each has 126 physical qubits, 28 logical qubits and checks of weight ten. The best distance is eight. This result concerns the specified support domain. It does not compare every generalized bicycle construction with the same n and k.

| Distance | First member indices of verified groups | Positions per group | Positions |
|---:|---|---:|---:|
| 2 | 0, 124 | 75 | 150 |
| 4 | 4, 120 | 75 | 150 |
| 6 | 1, 3, 7, 123, 127, 128 | 75 | 450 |
| 8 | 8, 121 | 75 | 150 |

The [published A2 member](../cyclic/validation.md) is at index 34. Its map from index 8 has unit 16 and native shifts 0 and 3. The second distance-eight group has representative 121. Two different groups need not be inequivalent under actions outside the declared affine relation.

## Independent verification

The producer prepared one 30-support index for the two weights and grouped the 900 positions by their ambient affine forms. The reader recomputed the counts, checked the 900 explicit maps and obtained the pair indices from a separate counting algorithm. Only 30 distinct syndrome supports needed ranking. The representative distance checks then supplied the complete histogram.

A separate physical pass selected every target by its index, expanded both constructions, formed the physical permutation, verified all 113,400 generator equations across X and Z and recomputed all 900 logical dimensions. This comparison exercises the original physical labeling. The mathematical reader can check the index partition without expanding every mapped target.

| Operation | Recorded work |
|---|---:|
| Producer index preparation | 10,810 |
| Producer affine grouping | 3,016,620 |
| Portfolio production over 12 representatives | 2,487,709 |
| Reader population count | 10,781 |
| Reader affine checks | 51,432 |
| Independent ranking of 30 distinct patterns | 320,910 |
| Reader workflow exclusion verification | 177,345 |

These counters use different charge conventions. They do not measure a common elapsed-time unit. The canonical aggregate receipt occupied 350,432 bytes. The slowest representative by production steps was index 121 at 1,237,426. One run measured 2.43 seconds for production including internal checks, 0.43 seconds for separate inspection and 6.93 seconds for the additional physical map comparison.

## Small and asymmetric cases

The small reference enumerates all support pairs through order four, minimizes the affine action independently and constructs both physical row spans. Over 448 domains the 630 indexed positions were covered by 220 assessed groups. Of these positions, 301 had finite exact distances and 329 had zero logical dimension. The 448 specifications included 264 empty domains, 66 containing only zero-dimensional members, and 118 with certified finite maxima.

At order six, two terms in A and four in B with divisor `0x3` and anchors at zero produced 14, 28 and 8 positions at distances two, three and four respectively. A separate weight-three pair domain with divisor one had 84 zero-dimensional members and 16 distance-two members. Its maximum was established by complete assessments despite the absence of a forced common ceiling.

## Reproduction

```sh
mkdir -p output
PYTHONPATH=src python scripts/benchmark_domain_coverage.py > output/domain-coverage.jsonl
```

The frozen campaign at `daa2f63` passed all 448 small domains, both order-six comparisons, the A2 sweep and seven controls on CPython 3.12.12. The controls distinguish missing actions from missing assessments, expose the effect of incomplete zero-dimensional coverage and exercise rejection and reader budgets. The output records all proof inputs and independent summaries. Use `--smoke` for orders one through three, the two order-six cases and the controls.
