# Verification of the order-63 maximum

[Documentation](../../README.md) / [Experiments](../README.md) / [Order 63](README.md)

The result concerns the [specified five-plus-five family](optimum.md). The [frozen experiment](../../../scripts/benchmark_rate_optimum.py) at `e70b416` on CPython 3.12.12 produced a complete mathematical receipt of 8,320,936 canonical JSON bytes. Its SHA-256 was `84c5b14a5869183e498d262e796b2143ddb0c7360dc6a118cbf5dc47e246b7d6`. Reproduction under a different runtime can change the bytes. Mathematical inspection checks the premises under fresh limits.

## Upper bound on the entire population

The [census](../../constructions/rates/validation.md) counted 788,000 anchored pairs encoding at least 28 qubits. The [target-nine screen](../../constructions/rates/screen.md) reduced 38 minimal divisor domains to nine substitution groups and excluded that target on two of them. It left at most 98,925 anchored pairs. The driver then analyzed one full affine cover per unresolved group. Each cover uses an actual domain member for each anchor.

| Group | Divisor | Anchored pairs per domain | Representative portfolios | Production steps | Verified upper |
|---:|---|---:|---:|---:|---:|
| 0 | `0x4081` | 680,625 | 0 | – | 6 |
| 1 | `0x455f` | 3,600 | 30 | 3,024,646 | 8 |
| 2 | `0x4aa9` | 225 | 3 | 188,154 | 6 |
| 3 | `0x4af3` | 900 | 12 | 957,528 | 8 |
| 4 | `0x8009` | 24,025 | 169 | 4,863,415 | 6 |
| 5 | `0x9683` | 2,025 | 17 | 1,372,835 | 6 |
| 6 | `0x9adf` | 900 | 6 | 1,985,824 | 10 |
| 7 | `0xa375` | 1,225 | 9 | 902,300 | 8 |
| 8 | `0x41049` | 4,225 | 0 | – | 8 |

The seven covers represent 32,900 indexed pairs before transport to other unit-related domains. Their 246 portfolios spent 13,294,702 production units. Cover construction separately spent 110,803,550 affine units. These accounting conventions differ. No comparison of wall-clock cost follows from their ratio. The complete reader verified the seven covers with 1,878,006 affine and 3,957,890 ranking steps. It also spent 3,420,327 workflow exclusion steps. Screen work and other costs are recorded separately.

For each cover the driver allowed up to 25,000 mapped members, 512 groups, 100 million affine units and 80 million portfolio production units. A single portfolio received at most four million steps and eight sampled regions. These were exploratory settings. The campaign froze the reproducibility procedure after pilot searches. It supplies a finite coverage proof, with no claim about the sampling policy's performance on unseen inputs.

## Independent counting and upper witnesses

The direct image comparison reconstructed 100,625 anchored placements across the seven unresolved groups and checked each target's domain rank. There were 100,325 distinct support pairs. Another 1,400 lay in overlapping classes already ruled out by the initial screen. The remaining 98,925 pairs had distances 2, 4, 6, 8 and 10 at counts 6,975, 14,700, 69,150, 7,200 and 900 respectively. This distribution describes **only the positions left by the initial screen**.

Only the six images of `0x9adf` can attain ten. Each contains exactly 900 anchored pairs at a single exact common gcd of degree 15. These six classes are disjoint. The representative's histogram contains 150 distance-ten positions, giving 900 anchored maximizers. Independent translation multiplies the count by 63²/25, yielding 142,884 unrestricted ordered presentations. The displayed input has 36 × 5² distinct anchored affine images. A transformation fixing it must be among the anchoring choices. Hence its affine stabilizer is trivial and its orbit exhausts the maximizers.

The [standalone upper verifier](../../../scripts/rate_optimum/independent_upper.py) used only the standard library. It extracted candidate masks, regenerated all 557,845 single supports and used a binary polynomial gcd to rebuild the required set. For 737,075 anchored pairs it checked a common nonzero word killed by the exact gcd and outside its ideal. For the remaining 50,925 pairs it used 72 templates to generate candidate physical logicals, checking each actual closure, nonmembership and weight. Zero positions remained unchecked. It also established the tighter upper of eight at exactly k = 28.

Removing group 6 from the composite proof left the maximum interval [8,14]. Altering a reported group maximum caused rejection. The smaller unequal-weight control gave maximum four and eight anchored maximizers among 50 positions. The control can be reproduced with `--smoke` and a fresh output directory.

## Lower bound on the selected member

The main proof used a weight-ten logical and complete Z-sector sparse branching through weight nine. The [separate fixed-code checker](../../../scripts/rate_optimum/check_126.py) uses literal check equations in both sectors. Each syndrome column has odd weight, so any closed pure word has even weight. A word of weight 2r splits into two equal-syndrome r-subsets. The checker anchors each half at site 0 or 63 by translation, then compares halves under a common normalized syndrome rotation. It retains all tied rotations of periodic syndromes. A nonzero difference must be a stabilizer for the exclusion to pass.

In each sector the checker visited 643,501 anchored half supports at weights one through four. There were two periodic halves of weight three. No nonempty half had zero syndrome and no normalized syndrome collision yielded a nonzero difference. Physical ranks were 48 and 48. Both weight-ten witnesses had odd overlap three with their weight-22 partners. This isolated check has no dependency on the branch solver or saved search data.

## Scope and earlier work

[Panteleev and Kalachev, Appendix B](https://arxiv.org/pdf/1904.02703#page=20) give the A2 example with parameters `[[126,28,8]]`. [Smarandache, Nourozi and Mitchell, page 15](https://arxiv.org/pdf/2612.07655#page=15) report the five-plus-five upper bound eight at exactly k = 28. Their weight-eleven examples use five and six terms, and include a distance-twelve code. [Lu and collaborators](https://arxiv.org/abs/2608.09115) discuss divisor-driven bicycle searches. The present calculations impose two weights of five and allow k ≥ 28. They establish no general upper bound for all length-126 CSS codes, no priority claim and no threshold or decoder result.
