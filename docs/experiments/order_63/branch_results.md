# Bounded refinement reduced block failures on both 126-qubit codes

[Documentation](../../README.md) / [Experiments](../README.md) / [Order 63](README.md)

On fresh 5% depolarizing noise, a bounded search after BP stalls
reduced block failure from **10.85% to 5.85%** on the [distance-ten
code](optimum.md) and from **10.60% to 5.80%** on A2. Both reductions
also held at 7% noise. The comparison between codes under either policy
leaves the sign of the difference unresolved.

The [protocol and reproduction commands](branch_protocol.md) were
frozen at `e787f9a`. The experiment used 2,000 fresh physical errors per
noise level, each applied to both presentations under both policies.
The codes encode 28 and 30 logical qubits respectively. Every block had
perfect syndrome measurements. All 16,000 decoder calls produced
accepted corrections. Each failure was a nontrivial logical residual.

## Changing the decoder

The original policy uses normalized min-sum BP followed by OSD0 on
nonconvergence. The [refined policy](../../decoding/branch.md) additionally
searches the same sector through weight nine, up to 1,024 visited
supports. It accepts only strict weight improvements.

Gains count original failures recovered by refinement. Losses count
original successes that refinement changed to failures. Each marginal
percentage has an approximate 99.4% Wilson interval. The last column
shows refined minus original block failure in percentage points.

| Code | p | Original failure % | Refined failure % | Gains | Losses | Difference (pp) |
|---|---:|---:|---:|---:|---:|---:|
| A2 | 0.05 | 10.60 [8.85, 12.65] | 5.80 [4.52, 7.41] | 96 | 0 | −4.80 [−6.73, −2.94] |
| Distance ten | 0.05 | 10.85 [9.08, 12.92] | 5.85 [4.56, 7.47] | 100 | 0 | −5.00 [−6.96, −3.10] |
| A2 | 0.07 | 34.45 [31.59, 37.43] | 23.80 [21.28, 26.52] | 213 | 0 | −10.65 [−13.31, −8.00] |
| Distance ten | 0.07 | 35.25 [32.37, 38.24] | 24.85 [22.29, 27.60] | 208 | 0 | −10.40 [−13.04, −7.78] |

The four difference intervals above and four below form one family
with at least 95% simultaneous coverage under the fixed sampling model.
Each uses the [paired discordance calculation](../memory/paired.md)
at confidence 99.4%. Endpoints round outward to two decimal places.
Zero observed losses leaves a positive upper bound on the probability
of a regression. A lower-weight correction can still change logical
class in the wrong direction.

## Changing the code

Here each row compares the distance-ten code to A2 under a common
decoder. Both columns of unique failures count blocks. The difference
is distance-ten minus A2 failure in percentage points.

| Policy | p | Both succeed | Distance ten only fails | A2 only fails | Both fail | Difference (pp) |
|---|---:|---:|---:|---:|---:|---:|
| Original | 0.05 | 1,722 | 66 | 61 | 151 | +0.25 [−2.59, 3.09] |
| Refined | 0.05 | 1,849 | 35 | 34 | 82 | +0.05 [−2.07, 2.17] |
| Original | 0.07 | 1,172 | 139 | 123 | 566 | +0.80 [−3.20, 4.79] |
| Refined | 0.07 | 1,410 | 114 | 93 | 383 | +1.05 [−2.53, 4.62] |

These intervals permit differences in either direction. Establishing
equivalence would require a specified tolerance and sufficient precision.
The study measures whole-block recovery on two fixed presentations.
Per-logical risk, other code lengths, thresholds and circuit noise require
separate evidence.

## Search and replay costs

Each row covers 4,000 binary sectors. A search starts only after OSD0.
Found includes ties. Replaced counts strictly lighter decisions.
Exclusions mean the radius was exhausted with no match. Cutoffs mean
the node budget ended the search. Either outcome retains OSD0.

| Code | p | Searches | Found | Replaced | Exclusions | Cutoffs | Nodes | CPU seconds, original → refined |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| A2 | 0.05 | 266 | 150 | 123 | 20 | 96 | 151,608 | 12.80 → 13.94 |
| Distance ten | 0.05 | 266 | 154 | 133 | 16 | 96 | 153,070 | 12.46 → 13.59 |
| A2 | 0.07 | 934 | 389 | 319 | 140 | 405 | 624,328 | 25.41 → 29.62 |
| Distance ten | 0.07 | 964 | 402 | 330 | 129 | 433 | 645,649 | 25.79 → 30.31 |

One run used four workers. Process CPU time inside decoder calls rose
about 9% at p = 0.05 and 17–18% at p = 0.07. These descriptive costs
exclude construction, transcript writing and replay. Both policies still
pay for OSD0. A cutoff supplies no evidence that a larger search would
have found a lighter word or improved the logical outcome.
An [exploratory reanalysis](coverage_decoding.md) applies a stronger
lower bound to the same stalled sectors.

The [reader](../../../scripts/branch_study/replay.py) regenerated the errors,
rechecked all recorded corrections and classified each residual by row
reduction. It reconstructed sector decisions using the separate BP and
branch decoders, including every cutoff. The [comparison](../../../scripts/branch_study/comparison.py)
verified both transcript digests and paired the same physical masks
at every index. Reinspection reproduced the eight effect summaries.
