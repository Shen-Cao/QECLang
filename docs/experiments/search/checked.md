# Selecting cyclic constructions using checked distance bounds

[Documentation](../../README.md) / [Experiments](../README.md) / [Search](README.md)

This finite study asks how many candidate assessments can be avoided by identifying common affine transformations of two cyclic supports, and which checked lower bounds remain reachable under equal ceilings. Every scored candidate is the explicit representative that the assessment checked. The original proposal, its RNG seed and its parent remain in the trial history. A positive distance claim about the original physical presentation requires a verified metric relation. [Cyclic affine actions and physical maps](../../analysis/catalog/cyclic_affine.md).

## Run and audit a study

```sh
mkdir -p output
qeclang checked-study run output/live.sqlite --lift 13 --terms 2 --strategy mutate \
  --identity affine --seed 104729 --trials 12 --max-evaluations 6 --max-total-exclusion-steps 60000
qeclang checked-study summary output/live.sqlite
qeclang checked-study trial output/live.sqlite --trial 2
qeclang checked-study audit output/live.sqlite
```

Repeating the run with a larger `--trials` target continues from the last
committed proposal under the same configuration and software provenance.
Every committed trial retains the raw supports, parent trial, identity
decision and assessment subject. The score orders the representative's
checked logical dimension, Pauli lower bound, negative maximum check weight
and negative maximum qubit degree. Parent selection prioritizes distance
before dimension and breaks a complete tie with the earliest committed
evaluation. Decoder behavior remains specific to the check presentation.

The summary reads the historical frontier. The read-only trajectory audit
opens one SQLite snapshot, regenerates each proposal and affine decision,
independently inspects each distinct assessment, and checks the cache links,
parent choices and aggregate accounting. Its reader limits are supplied by
the auditor. The receipt identifies the producing and inspecting runtimes.
Work counts from discarded attempts and actual historical elapsed time
remain producer reports. Generated SQLite databases and full proof JSON
belong under an ignored output directory.

## Use a checked tie decision during mutation

The `feedback-study` command creates a separate SQLite study. Each fresh
eligible assessment competes with the current parent. The ordinary priority
order uses the original certified distance lower bound, logical dimension,
check weight and qubit degree. When these four values tie, `refine_ties`
promotes the challenger only if its checked lower bound exceeds the
incumbent's checked upper bound. The next mutation uses the selected
representative. Restarts continue to use the configured trial schedule.

```sh
mkdir -p output
qeclang feedback-study run output/feedback.sqlite --lift 13 --terms 2 --trials 12 \
  --seed 104729 --restart-interval 5 --max-evaluations 6 \
  --max-total-exclusion-steps 60000 --max-exclusion-steps 20000 \
  --pair-depth 5 --pair-method syndrome_classes --pair-steps 25000 --max-comparisons 3
qeclang feedback-study summary output/feedback.sqlite
qeclang feedback-study trial output/feedback.sqlite --trial 2
qeclang feedback-study audit output/feedback.sqlite
```

A comparison spends from the same exclusion-production allowance as fresh
assessments. A comparison whose evidence does not fit the remaining receipt
space retains the incumbent and charges the work already performed. Each
proposal and its parent decision commit together. The full audit replays
selection and checks the retained proofs. Historical work on discarded
attempts remains a producer report. The `earliest` mode supplies the original
tie rule for a matched control. The experiment reports outcomes on fresh orders
and separates certified interval changes from changes in actual parent distance.
[Feedback study design and results](feedback.md).

## Fixed cohort and budgets

The two lifts have orders 11 and 13, with two distinct terms in each scalar seed over GF(2). These orders are held out from the earlier study at lifts 3, 5 and 7. Each order runs four arms, crossing random sampling or greedy mutation with exact-description identity or affine normalization. Each arm uses seed 104729, 12 proposals, a restart interval of five, at most six fresh assessments, at most 20,000 exclusion-production steps per assessment, and at most 60,000 exclusion-production steps across the study. Affine normalization has a separate 20,000-step allowance per proposal. Execution, independent inspection, proof storage and normalization have separate policies recorded in the output. The experiment fixes ceilings in advance and reports actual expenditures.

The random arms at a fixed order must propose identical pairs of supports on all 12 trials. In the mutating arms, the eligible parent has the highest checked full-distance lower bound, then the largest dimension, smallest maximum check weight, smallest maximum qubit degree, and earliest first evaluation. Mutation changes the selected representative's support. Different representatives or scores can therefore lead to different subsequent raw proposals, including when the same numbered parent wins. Every study pauses at six committed trials and resumes to 12. A second uninterrupted affine/mutation run at order 13 checks the complete proposal, parent, score and budget history against the resumed run.

## Independent oracle

For each evaluated representative the external checker builds the ordered binary rows directly from its supports. At row `r`, the X check contains `r + A` in the first block and `r - B` in the second. The Z check contains `r + B` and `r - A`, using cyclic indices. The checker closes each finite row span under XOR and reads the ranks from the span cardinalities. It independently counts maximum row weight and maximum total site degree. For each positive-dimensional code it enumerates X and Z supports by increasing weight and checks the opposite syndrome and stabilizer membership. The first surviving support gives an exact sector distance. The maximum weight is the smaller of five and the assessed Pauli upper bound, with 100,000 support candidates per sector. An interrupted layer retains the lower bound established by fully exhausted lighter layers. For `k=0` the dimension settles the absence of logical qubits.

For affine selection, a separate finite-unit and translation enumeration checks the normalized support tuples. These calculations are outside the matched search budgets. Identity checks at the support level, raw proposals, assessed representative distances, and oracle results have distinct fields in the output.

## Observed selection and cost

The measured implementation, driver and independent oracle are available
together at `58c151d`. The final capture passed all 15 snapshot audits.

All eight arms reached a checked distance lower bound of four. Affine selection assigned representative scores to all 48 proposals using 21 fresh assessments. Exact-description selection used 24 fresh assessments, served four exact repeats from cache and left 20 proposals without evaluations at its six-assessment cap. The random arms have identical raw inputs. The mutating arms share only their three restart proposals at each lift, even though all nine mutations selected the same numbered parent in both arms.

Each row represents 12 proposed constructions. Raw descriptions count distinct support pairs within that arm. The orbit column counts distinct pairs after the independent affine reduction. A cache hit assigns the previously checked representative score, and a cap refusal leaves the current proposal unscored. Exclusion steps count the actual production work for fresh assessments. Affine steps count normalization and action verification in different units from exclusion production.

| Lift | Proposals | Identity | Raw descriptions | Orbits | Fresh assessments | Cache hits | Cap refusals | Exclusion steps | Affine steps |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|
| 11 | Random | Description | 12 | 5 | 6 | 0 | 6 | 5,453 | 0 |
| 11 | Random | Affine | 12 | 5 | 5 | 7 | 0 | 4,564 | 4,320 |
| 11 | Mutate | Description | 10 | 5 | 6 | 2 | 4 | 5,460 | 0 |
| 11 | Mutate | Affine | 10 | 5 | 5 | 7 | 0 | 4,564 | 4,320 |
| 13 | Random | Description | 12 | 5 | 6 | 0 | 6 | 7,017 | 0 |
| 13 | Random | Affine | 12 | 5 | 5 | 7 | 0 | 5,683 | 5,112 |
| 13 | Mutate | Description | 10 | 5 | 6 | 2 | 4 | 6,944 | 0 |
| 13 | Mutate | Affine | 10 | 6 | 6 | 6 | 0 | 6,800 | 5,112 |

The two identity modes spent 24,874 and 21,611 exclusion steps in total. Affine selection also spent 18,864 normalization and action-check steps. In read-only replay, the description and affine arms checked 48 and 42 rank certificates and used 17,146 and 13,894 exclusion-verification steps, respectively. Twenty-three of the 27 affine cache hits involved a new raw description. This cohort has a particularly small space of affine representatives. At prime order `L`, one can translate and scale the first pair to `{0,1}`. The second difference is determined up to sign after that scaling, giving exactly `(L−1)/2` representatives. Thus the 3,025 and 6,084 possible ordered raw support pairs at these lifts collapse to five and six representatives, respectively.

All 45 fresh ordinary assessments had dimension two, maximum check weight four, and maximum qubit degree four. The oracle completed both distance searches for each. Its distance lay inside every assessed Pauli interval. Thirty-eight assessments already gave an exact checked interval and seven retained a gap. The four order-13 arms each evaluated a representative with oracle distance five. In both mutation arms trial 2 was such a candidate. The description arm scored it with interval `[4,5]` and the affine arm with `[4,6]`. In the affine arm the assessed supports were `A={0,1}, B={0,5}` at trial 2 and `A={0,1}, B={0,4}` at trial 0. Their checked lower bounds tied, although trial 0 had oracle distance four. The deterministic earliest-trial rule kept trial 0 as the parent of every mutation. Additional assessments can improve coverage while leaving this parent choice unchanged until the evidence separates the scores.

## Controls and reproduction

```sh
mkdir -p output
PYTHONPATH=src python scripts/benchmark_checked_study.py \
  --output-dir output/checked-studies > output/checked-studies.jsonl
```

Use a fresh directory for each run. JSONL records give every raw support pair, parent trial, normalization decision, representative score, budget charge and external oracle result. SQLite retains the full representative assessment records for inspection. The driver independently inspects each fresh saved score, verifies every parent and Pareto entry, and compares the order-13 uninterrupted run against the split run. Final validation requires stable source and driver hashes.

At order five, a monomial input had `k=0` and received no finite distance or objective. Zero normalization steps produced no representative. A four-term input limit admitted the normalization of one two-term A/B description and then refused the action check, which reads both the input and the candidate representative. All 48 ordinary affine proposals were refused with the four-term limit in the initial run. The reported comparison kept the RNG schedule and study budgets and allowed eight combined terms for the action check. A run with zero assessment slots retained its raw proposal without a score. Zero rank payload yielded an ineligible assessment. With a zero *total exclusion* budget, independent upper-witness inspection still produced an eligible interval of `[1,3]` and recorded zero producer steps. The run retains both incomplete and scored results at their actual assurance levels.
