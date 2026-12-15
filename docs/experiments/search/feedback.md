# Feeding checked distance comparisons back into cyclic search

[Documentation](../../README.md) / [Experiments](../README.md) / [Search](README.md)

On four held-out mutation streams, refining tied parents changed none of the 48 proposals and none of the final incumbents. Both policies selected representatives of distance five in all four streams. Refinement improved the checked lower bound on three of those incumbents. On the earlier order-13 control, a strict promotion changed seven subsequent mutation proposals and improved the selected distance from four to five. [Original contender experiment](refinement.md).

## Search policy and fixed cohort

Each arm proposes 12 scalar cyclic constructions with two terms per seed. Affine normalization fixes the assessment subject. Initial selection compares checked distance lower bound, dimension, negative maximum row weight and negative maximum site degree, in that order. `earliest` retains the earliest candidate on a complete tie. Under `refine_ties`, a tied, newly assessed challenger can replace its incumbent when its checked distance lower bound exceeds the incumbent's checked upper bound. A cache hit retains its original score. Mutation uses the current winner, and trial indices divisible by five restart independently.

The held-out orders are 17 and 19. Both use seeds 104723 and 130363. The two policies share the same RNG schedule, restart interval and six-assessment ceiling within each stream. Each arm has a total of 60,000 producer steps shared by initial assessments and comparisons. An initial assessment can spend 20,000 through weight three. A pair can spend 25,000 with at most two representative refinements, using the syndrome-class method through weight five. At most three comparisons can run. Receipt storage permits 1,000,000 bytes per comparison and 3,000,000 total. All parameters were fixed before sampling the held-out runs.

## Held-out outcomes

The interval columns include all checked evidence retained for the final representative. Each control/feedback pair has the same final representative and an independently enumerated distance of five. The number of trials refers to committed raw proposals. All eight held-out arms used their six-assessment allowance.

| Order | Seed | Earliest incumbent interval | Feedback incumbent interval | Comparisons | Earliest initial steps | Feedback initial steps | Feedback comparison steps |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 17 | 104723 | [4,5] | [5,5] | 2 | 9,808 | 9,808 | 25,872 |
| 17 | 130363 | [4,6] | [5,6] | 3 | 10,151 | 10,151 | 49,847 |
| 19 | 104723 | [4,5] | [5,5] | 3 | 11,921 | 11,921 | 48,079 |
| 19 | 130363 | [4,8] | [4,8] | 3 | 11,955 | 8,816 | 51,183 |

Five of the 11 comparisons proved the incumbent strictly better. Six retained overlapping intervals. Across each policy's 48 proposals, 24 consumed fresh assessments, 19 reused representative scores and five reached the assessment cap. Among the cache hits, 18 involved a new raw description. The provenance records distinguish the proposal, its parent and the representative whose physical distance was checked.

At order 19 with seed 130363, two comparisons used their full 25,000-step allowances. The shared budget restricted later initial assessments. Trials 5 and 6 retained witness intervals of `[1,3]` and `[1,2]`, while the earliest arm certified distances three and two for the same candidates. The greatest distance among the evaluated representatives had a checked interval of `[5,8]` in this arm, while the incumbent's own interval remained `[4,8]`. A better lower endpoint on a challenger did not establish a strict ordering. Direct enumeration assigned distance five to the incumbent and to the best evaluated representative.

| Held-out work across four streams | Earliest tie | Refine ties |
|---|---:|---:|
| Fresh assessments | 24 | 24 |
| Initial exclusion-production steps | 43,835 | 40,696 |
| Additional comparison-production steps | 0 | 174,981 |
| Total exclusion-production steps | 43,835 | 215,677 |
| Retained comparison-receipt bytes | 0 | 991,025 |
| Rank records verified by trajectory reader | 48 | 168 |
| Exclusion-verification steps in trajectory reader | 34,094 | 341,268 |

The reader rechecks distinct assessments, pair evidence and the parent actually used for each mutation. Verification uses its own work units. The raw records include read sizes, normalization work, timings and the original comparison allowances. On these four streams the additional expenditure improved distance evidence without improving the selected code's distance.

## Mechanism, oracle and replay controls

The known order-13 control uses seed 104729. Trial 2 strictly improved on incumbent 0, and trial 3 mutated the promoted representative. Seven of the 12 raw proposals differed between policies, including seven mutations whose parent differed from the earliest highest-scoring candidate in that arm's history. The earliest policy finished with oracle distance four and feedback finished with oracle distance five. Both comparison receipts remained in the database. A third run allowed zero pair-production steps while permitting the same initial assessments. It kept trial 0, used zero additional steps and reproduced the earliest policy's proposals. These controls are excluded from the held-out table.

The independent oracle writes both cyclic check matrices directly from the retained supports, checks commutation, and closes the two row spans under XOR with at most `2^18` elements per sector. It reads rank from span cardinality and enumerates physical X and Z supports by increasing weight. A zero-syndrome word outside the stabilizer span is a logical witness. Each sector gets at most 750,000 candidates through weight six. On exhaustion, fully excluded lighter layers supply the lower bound and the checked whole-first-block logical supplies an upper bound. That block has odd weight, each opposite-sector row touches it twice, and every same-sector generator has even first-block parity. The oracle checks those claims against the actual rows and spans.

The held-out union contained 17 different representative manifests. Independent finite-unit/translation search checked the affine minima against the raw supports. At prime order `L`, translating and scaling the first binomial to `{0,1}` leaves `(L−1)/2` possible second differences up to sign. The union covered all eight normalized forms at order 17 and nine at order 19. Direct support enumeration completed for every representative. Seven had distance five, four had distance four, four had distance three, and two had distance two. It tested 1,377,289 physical candidates across both sectors of the 17 representatives. The oracle ran outside the search budget and its results never affected parent selection. These maxima concern this finite two-term family of representatives.

```sh
mkdir -p output
PYTHONPATH=src python scripts/benchmark_feedback.py \
  --output-dir output/feedback-search > output/feedback-search.jsonl
```

Use a fresh directory for each campaign. Each arm commits six trials, reopens the database, and finishes at 12. An uninterrupted repeat at order 19, seed 130363, rechecks the full sequence, scores, comparison receipts and resource totals. JSONL retains budget refusals and errors. A successful summary requires a checked offline audit for every trajectory, both mechanism controls, matching uninterrupted replay, and stable source and driver hashes.
