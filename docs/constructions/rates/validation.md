# Fixed-weight dimension census

[Documentation](../../README.md) / [Constructions](../README.md) / [Rate constraints](README.md)

The [order-63 case](../../../examples/rates/order_63.json) has 126 physical qubits, 63 checks in each sector and five terms in each seed. The prescribed rate floor is 28/126. Across all possible supports there are 49,404,690,149,409 ordered pairs. The census examined 557,845 anchored single supports, using the same histogram for both seeds. It combined 146 exact single-support gcd groups in 21,316 ordered products.

## Eligible dimensions

| k | Anchored pairs | All ordered pairs |
|---:|---:|---:|
| 28 | 700,200 | 111,163,752 |
| 30 | 72,000 | 11,430,720 |
| 34 | 5,400 | 857,304 |
| 36 | 7,650 | 1,214,514 |
| 40 | 1,350 | 214,326 |
| 42 | 600 | 95,256 |
| 48 | 750 | 119,070 |
| 66 | 50 | 7,938 |
| **At least 28** | **788,000** | **125,102,880** |

There are 60 realized eligible common gcds and 38 divisibility-minimal ones. The 38 domains contain 789,700 anchored pairs with repetitions. Exactly 1,400 positions in the union belong to more than one domain, accounting for 1,700 extra occurrences. The [A2 distance census](../domains/coverage_validation.md) covers 900 of the 700,200 anchored pairs at k = 28. Its verified distance maximum of eight applies only to that divisor domain.

At order 24, four terms per seed and k ≥ 6, the two minimal divisors are `0x9` and `0xf`. Their intersection uses the least common multiple `0x2d`. There are 427² + 451² − 115² = 372,505 anchored pairs in the union and 13,410,180 without the anchor. The [A3 optimum](../domains/optimum_validation.md) concerns the first of these two domains.

## Independent controls

For every ordered weight pair through cyclic order six, the small physical reference formed every binary lift and compared both check ranks with the polynomial identity. The 139 specifications accounted for 5,460 ordered positions, including 1,497 anchored positions. The minimum dimension was one. This retained 1,563 positions, including 471 anchored ones.

At orders 24 and 63 a second reference computes the physical cyclic row span of one support from each translation orbit. The monic generator of the ideal is its nonzero element of least degree. Elimination from the high bit recovers that generator. The reference counts the actual translation period and distinct anchored rotations, so it also checks the population scaling on periodic inputs. It then combines the two single-support distributions by ordinary polynomial gcd.

All 40 minimal divisor domains, each with and without the anchor, additionally passed independent [domain counting](../domains/indexing.md). The larger reference never materialized all support pairs. The mathematical census and its reader operated with binary lowering disabled.

| Order | Producer work | Reader work | Producer seconds | Reader seconds | Cyclic-row reference seconds |
|---:|---:|---:|---:|---:|---:|
| 24 | 12,321 | 40,352 | 0.002 | 0.005 | 0.004 |
| 63 | 3,414,346 | 26,352,435 | 0.202 | 2.624 | 4.063 |

The time columns give single-run observations for the named stages. Producer and reader steps are algorithm-specific operation counts. The figures exclude verification of the 80 exported domains and JSONL encoding.

## Reproduction

```sh
mkdir -p output
PYTHONPATH=src python scripts/benchmark_cyclic_rate.py > output/cyclic-rate.jsonl
```

The frozen run at `4024bde` passed all 139 small cases, both focal cases, 80 indexed domain counts and ten alteration or quota controls on CPython 3.12.12. The output includes the policies, individual spectra, source hashes and independent reference counts. Use `--smoke` for orders one through three and the order-24 case.
