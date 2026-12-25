# Spending additional evidence work on a tied parent decision

[Documentation](../../README.md) / [Experiments](../README.md) / [Search](README.md)

The earlier two-term cyclic study selected parents by a certified distance lower bound. At order 13 its mutation arms kept trial 0 when trial 2 tied its lower bound of four. Independent literal support enumeration put their actual distances at four and five. This experiment asks whether additional checked evidence can establish the ordering the parent policy could use. [Original cohort and search budgets](checked.md).

## Fixed design

Use trial 0 as incumbent and trial 2 as challenger in the order-11 and order-13 mutation histories, in both exact-description and affine identity modes. All conclusions concern the scored representative recorded by the study. Each of the four pairs is compared with shared additional exclusion-production ceilings of 0, 100, and 250,000 steps. Each pair permits two representative refinements, a maximum exclusion depth of four, and the syndrome-class method, which uses half-support exclusion at depth four. A policy may finish early. The comparison reads the study without adding trials or changing parents.

The targeted policy starts from checked intervals and chooses which threshold and arm could resolve the comparison. A larger checked lower bound alone need not imply a larger distance. Strict challenger superiority requires the new challenger lower bound to exceed the incumbent upper bound. Reversing that inequality decides incumbent superiority. Identical representative manifests or identical single-point intervals can establish equality.

The matched fresh-assessment control uses the same two representative manifests and the same archived X and Z upper-witness certificates. It reconstructs the checks, verifies each older score, then runs a fresh depth-four assessment on the challenger followed by the incumbent, with the unspent portion of the same shared producer budget. It always assesses both arms, including at zero producer budget, without preparing a new logical basis. Its report records the newly checked intervals as well as their intersections with the previously checked intervals. The final decision uses the intersections. The two policies have equal work ceilings and can spend different amounts. Producer steps, evidence verification and reloading the earlier study are measured separately.

Two additional order-13 controls use affine trials 0 and 9, which scored the same representative, and description trials 0 and 6, where the second proposal reached the study's evaluation cap. A third control gives the order-13 affine pair the 250,000-step budget and a single representative refinement. It separates improvement in one interval from proof of a strict ordering. Independent brute support enumeration from the earlier study checks the finite distance of each eligible representative. Those distances are withheld from both comparison policies. No statistical population claim follows from these four preselected pairs.

## Observed decisions

At both order-13 presentations, the additional evidence justified selecting trial 2 over trial 0 on distance. The order-13 affine challenger still had checked distance `[5,6]`. An upper bound of four for the incumbent was sufficient to settle the decision. The independent physical-support oracle found distances four and five.

| Lift and identity | Incumbent before → after | Challenger before → after | Checked decision at 250,000 | Targeted producer steps | Fresh producer steps |
|---|---|---|---|---:|---:|
| 11, description | [4,4] → [4,4] | [4,5] → [4,4] | Equal | 2,353 | 6,155 |
| 11, affine | [4,4] → [4,4] | [2,2] → [2,2] | Incumbent better | 0 | 2,307 |
| 13, description | [4,4] → [4,4] | [4,5] → [5,5] | Challenger better | 7,808 | 10,034 |
| 13, affine | [4,5] → [4,4] | [4,6] → [5,6] | Challenger better | 9,333 | 13,704 |

The fresh comparator reached the same final intervals when intersected with the archived evidence. At the two smaller ceilings, fresh assessments returned only `[1,U]` from the supplied witnesses. Intersecting them with the earlier scores restored every prior endpoint. On the order-11 affine pair, the historical intervals already established the strict ordering. The targeted policy spent zero additional producer steps there under all three ceilings.

| Shared producer ceiling per pair | Conclusive with targeting | Conclusive with fresh assessments and prior evidence | Strict orderings | Total targeted steps | Total fresh steps |
|---:|---:|---:|---:|---:|---:|
| 0 | 1/4 | 1/4 | 1/4 | 0 | 0 |
| 100 | 1/4 | 1/4 | 1/4 | 298 | 396 |
| 250,000 | 4/4 | 4/4 | 3/4 | 19,494 | 32,200 |

With only one call allowed on the order-13 affine pair, excluding both challenger sectors through weight four cost 7,808 steps and improved its interval from `[4,6]` to `[5,6]`. The incumbent interval `[4,5]` still touched it at five. The second call found a weight-four incumbent witness for another 1,525 steps and established strict separation. Threshold refinement can therefore stop as soon as a witness decides one side of the question, while proving the lower bound requires exclusion in both CSS sectors.

## Evidence and reconstruction cost

The table sums the four ordinary pairs at the 250,000-step ceiling. The targeted comparisons made four representative refinements altogether. The fresh control made eight assessments and imported 16 archived upper witnesses. Both policies independently checked the earlier ranked scores. The targeted reader also rechecked each starting score inside a refinement, while the fresh control reconstructed and ranked each code from its manifest. The JSONL separates these stages and records their elapsed times.

| Work counter | Targeted comparison | Fresh assessments with archived evidence |
|---|---:|---:|
| Additional exclusion-production steps | 19,494 | 32,200 |
| New workflow execution, exclusion-verification steps | 40,352 | 46,836 |
| Independent exclusion-verification steps, including historical scores | 32,442 | 31,172 |
| Historical or newly produced rank records checked | 24 | 32 |
| Historical and repeated lift-comparison units | 3,212 | 2,112 |

Fresh reader verification comprised 7,754 steps on the archived scores and 23,418 on the new assessments. A separate offline check of the four targeted receipts used a further 32,442 exclusion-verification steps. It reconstructed the comparison from the evidence without reopening SQLite or invoking an exclusion producer. Production and verification counts meter different operations. Here targeting saved 12,706 additional producer steps and used 1,270 more independent verification steps before the optional offline replay. These finite measurements do not establish an end-to-end speedup.

Affine trials 0 and 9 yielded the same representative and consumed zero additional exclusion-production steps. The study-cap control retained its unscored challenger and the standalone reader reported no finite comparison. Neither control enters the four-pair success fractions.

## Reproduction

First run the [checked-study campaign](checked.md#controls-and-reproduction)
to create the order-13 affine database. Compare trials 0 and 2, then check
the receipt. The inspection command needs only the receipt.

```sh
mkdir -p output
test -s output/checked-studies/l13_mutate_affine.sqlite || exit 1
qeclang checked-study decide output/checked-studies/l13_mutate_affine.sqlite \
  --incumbent 0 --challenger 2 --max-calls 2 --max-exclusion-steps 250000 \
  --exclusion-through 4 --exclusion-method syndrome_classes > output/contenders.json
qeclang checked-study inspect-decision output/contenders.json
```

`decide` exits with status 0 for a conclusive decision and 2 when the comparison remains open or a limit prevents a decision. For exit 2, inspect the receipt before interpreting an open decision. Missing or invalid output is a run failure. The command reads one database snapshot. An exhausted refinement can retain the independently checked baseline for that arm. The standalone reader reconstructs the representatives from the recorded supports, verifies their finite bounds, and derives their ordering. Its own work limits apply. A valid unresolved interval comparison passes inspection. Database authorship, historical parent selection and actual producer expenditure are outside the scope of this offline check. The [trajectory audit](checked.md) covers proposal and parent history.

To repeat all paired conditions and their controls, run the experiment driver.

```sh
mkdir -p output
PYTHONPATH=src python scripts/benchmark_refinement.py > output/threshold-refinement.jsonl
```

The default regenerates the four mutation studies in a temporary directory using the fixed study policies. Pass `--study-dir output/checked-studies` to reuse the databases generated by the checked-study campaign. Each condition includes its full portable decision receipt, the standalone inspection, the finite support oracle, and fresh-assessment proofs where applicable. The driver compares database content hashes before and after the read-only comparisons. It retains unresolved conditions and exits unsuccessfully if a verification, source-stability or database check fails.
