# Checking domain-wide distance ceilings

[Documentation](../../README.md) / [Constructions](../README.md) / [Divisor domains](README.md)

For a target of at least four, the [conditional bound](distance.md) ruled out 288 of the 388 small domains containing a positive-dimensional member. The experiment computed the true distance of every such member in the census. No bound excluded an attainable distance.

## Population and physical checks

The sweep covers all 1,618 [small specifications](validation.md) through cyclic order six. Of these, 1,068 domains were empty and 162 contained only codes with zero logical dimension. Both categories are excluded from the rejection comparison. There were 9,611 pair positions, including 4,923 with zero logical dimension. One presentation can appear in multiple domains.

For the other 4,688 positions the physical oracle explicitly constructed the stabilizer spans, enumerated finite supports in both sectors and found the minimum weight outside each span at zero syndrome. The distance distribution was 598 at one, 2,358 at two, 1,556 at three and 176 at four. A domain word was available at 4,460 positions. It attained the actual distance at 854 and supplied a larger upper bound at 3,606. The other 228 had no bound from this rule.

Each available word was materialized and checked independently on the member. The oracle also classified both possible block placements.

| VV placement | CC placement | Positions |
|---|---|---:|
| Logical | Logical | 2,546 |
| Logical | Stabilizer | 685 |
| Stabilizer | Logical | 685 |
| Logical | Detectable | 272 |
| Detectable | Logical | 272 |

The last two rows occur with the separate empty-seed rule. For the common annihilator construction, both placements are closed. The 685 cases requiring the second block demonstrate why always returning the first placement would be unsound.

## Domains containing published inputs

Each specification uses the Z chart divisor, both native weights and an anchor in each nonempty support, as in the [rank and selection study](validation.md). The receipt asserts one upper bound throughout the domain. The last column comes from the [separate portfolio experiment](../cyclic/distance/portfolio_validation.md) on one particular input.

| Domain | Common upper | Additional Gray words | Producer steps | Reader steps | Published member's checked interval |
|---|---:|---:|---:|---:|---:|
| A1 | 56 | 8,191 | 8,439 | 199 | [12,38] |
| A2 | 22 | 8,191 | 8,323 | 113 | [8,8] |
| A3 | 8 | 0 | 41 | 37 | [8,8] |
| A4 | 23 | 0 | 70 | 49 | [9,9] |
| A5 | 42 | 15 | 193 | 139 | [13,19] |
| A6 | 18 | 0 | 487 | 495 | [15,15] |

A2 improved from its initial cofactor weight 30 to 22. A3, A4 and A6 have binomial effective divisors. On the repeated-root control at order 512, the cofactor alone rules out distance three. The first, middle and last indexed members each admitted the physical weight-two witness.

## Reproduction

```sh
mkdir -p output
PYTHONPATH=src python scripts/benchmark_divisor_bound.py > output/divisor-bound.jsonl
```

The frozen run at `9089bbc` passed all census specifications, six published cases, the repeated-root control and eight alteration or quota controls on CPython 3.12.12. The domain-bound calculation disabled physical lowering. Separate physical references checked original-site membership, syndromes, weights and odd overlap. Large cases used binary rank and membership tests without an exhaustive distance search.
