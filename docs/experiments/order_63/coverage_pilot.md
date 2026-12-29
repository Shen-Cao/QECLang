# Does coverage pruning reduce cutoffs on fresh errors?

[Documentation](../../README.md) / [Experiments](../README.md) / [Order 63](README.md)

In a prespecified 256-pair feasibility pilot on the fixed
[ordered presentation](ordered_evidence.md) of the `[[126,30,10]]` code,
with independent-site depolarizing noise at p = 0.07 and perfect
syndromes, coverage pruning reduced the observed fraction of blocks
reaching the node limit in at least one sector from **45/256 (17.58%)**
with packing to **9/256 (3.52%)** with coverage.

The paired coverage-minus-packing difference was **−14.0625 percentage
points**. The paired 95% interval was **[−21.28, −6.77] percentage points**,
rounded outward. The interval lies entirely below zero, meeting the
prespecified criterion for **reduction**.

## Paired design

On 2026-12-30, both policies received the same 256 fresh physical errors.
Only the branch bound changed. One policy used packing alone and the
other added the [coverage bound](../../decoding/branch.md#additional-coverage-bound).
Both policies shared decisions from belief propagation (BP) and order-zero
ordered-statistics decoding (OSD0). Only an OSD0 fallback triggered a search.

The decoder processed X then Z, alternating which policy ran first on
successive triggers. Both used the same tie order, a weight limit of nine
and a cap of 1,024 visits per triggered sector per policy. A search replaced
the OSD0 correction only if it found a strictly lighter one. A cutoff left
the minimum unresolved and kept the OSD0 correction for scoring.

## Block cutoffs and sector searches

The primary endpoint counted a block once if either sector still had
work pending after 1,024 visits. All 256 pairs were verified and counted,
including the 160 blocks with no search. No block had a cutoff under
coverage alone.

| Block event | Neither | Coverage only | Packing only | Both |
|---|---:|---:|---:|---:|
| At least one sector cut off | 211 | 0 | 36 | 9 |
| Logical failure (exploratory) | 193 | 0 | 12 | 51 |

For each policy, 72 blocks triggered one search and 24 triggered two.
Counting blocks with two cutoffs only once gives 48 − 3 = 45 blocks
with a cutoff under packing and 10 − 1 = 9 under coverage.

| Policy | Sector opportunities | Starts | Sector cutoffs | Blocks with two cutoffs | Visits |
|---|---:|---:|---:|---:|---:|
| Packing | 512 | 120 | 48 | 3 | 78,764 |
| Coverage | 512 | 120 | 10 | 1 | 27,221 |

## Exploratory logical failure

Logical failure was 63/256 with packing and 51/256 with coverage. The
exploratory difference was −4.6875 percentage points, with a separate
paired 95% interval of [−9.66, −0.06] percentage points, rounded outward.
The [paired intervals](../memory/paired.md#reading-a-run) apply separately.
There is no simultaneous confidence claim across the two endpoints.

Recovery required both residuals to belong to their respective stabilizer
row spaces. Coverage changed corrections on 21 blocks, with 12 recoveries
gained and none lost. A lighter correction does not guarantee recovery.

## Scope

This feasibility pilot covers one presentation, noise rate and pair of
weight and node limits. It establishes neither equivalence nor a general
confirmatory result. Fewer visits do not establish a timing advantage.
The findings do not extend to other codes, sizes, budgets, noise rates,
circuit noise, thresholds or scaling.

[Archived stalls](coverage_decoding.md), prior samples and dummy inputs
contributed no observations. The pilot plan and evidence are not
distributed with this checkout. The tracked files alone cannot reproduce
the pilot.
