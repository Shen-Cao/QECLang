# Auditing saved cyclic-study claims

[Documentation](../../README.md) / [Experiments](../README.md) / [Search](README.md)

`audit_trial` reconstructs one saved scalar cyclic proposal, checks its lowering to a positive CSS presentation, prepares fresh rank/distance evidence, and compares that evidence with the saved evaluation. It opens the study read-only. It does not revise proposals, cached evaluations, Pareto objectives, or historical provenance.

To create the example database, run the [finite campaign](#predeclared-finite-campaign)
once. The second command below deliberately disables exclusion work.

```sh
qeclang study-audit output/study-audit/lift_5_random.sqlite --trial 0
qeclang study-audit output/study-audit/lift_5_random.sqlite --trial 0 \
  --max-exclusion-steps 0
```

The API is `qeclang.experiments.study_audit.audit_trial(path, trial, *, limits=AssessmentLimits(), ...)`; `AssessmentLimits` lives in `qeclang.experiments.assessment`. The returned `qeclang.study_audit.v1` record retains `origin`, unchanged `stored` evaluation data, current policies/runtime, the checked `lowering`, fresh `assessment`, and `comparison`. Missing or malformed inputs raise typed API errors. The CLI distinguishes these failures from a mathematical contradiction; `unresolved` and `contradiction` both return exit status 2 while retaining their distinct JSON statuses.

## What is checked

The reader checks the metadata/configuration/cache fingerprints and that the saved supports reproduce the declared scalar cyclic construction. It then compares the actual expanded check rows with the specified regular group action, under a separate lowering-comparison budget. The endpoints and guarantees of that check remain in `lowering`.

Fresh binary rank certificates establish the check ranks and \(k\). Logical representatives provide independently checked upper witnesses. The assessor attempts [weight-three exclusion](../../analysis/distance/low_weight_three.md); when it finds a lower-weight logical, it can retry a strictly smaller exclusion layer. All attempts share the current `max_exclusion_steps` allowance. It executes a data-only evidence program and independently inspects the resulting finite intervals. Rank-zero logical cases retain `no_logicals`, with no artificial finite distance.

Saved upper witnesses are checked again against the reconstructed code. Three comparison fields must be distinguished:

| Field | Meaning |
|---|---|
| `assessment.sectors[s].interval` | Finite interval from the fresh assessment's own inspected evidence, or null |
| `comparison.sectors[s].interval_relation` | Numerical relationship between that fresh interval and the saved interval |
| `comparison.sectors[s].joint_checked` | Fresh checked lower bound, or the trivial lower bound one, combined with independently revalidated upper witnesses |

`checked_refinement` can strengthen a saved bound. `same_interval` means equal nonsingleton intervals, not exact distance. `witness_supported` can close a gap in the comparison using a revalidated saved upper witness without borrowing an unverified historical lower bound. Overlap alone cannot validate a stronger saved lower bound. Invalid saved witnesses and numerical interval contradictions have separate diagnostic fields; `comparison.record_issues` also retains internal inconsistencies in the historical evaluation.

Top-level `consistent` therefore does not mean that distance is known exactly. A resource refusal may preserve a checked coarse interval, while an unsupported comparison remains `unresolved`. The audit does not certify historical candidate counts, proposal decisions, objective optimality, or the physical novelty of a code.

## Predeclared finite campaign

The driver fixes all cases and seeds before examining their audit outcomes:

```sh
mkdir -p output
python scripts/benchmark_study_audit.py --output-dir output/study-audit \
  > output/study-audit.jsonl
```

Use a fresh campaign directory and output filename for another run. Existing campaign directories are refused. The script generates all seven studies before entering its audit phase; the usual [study generator](studies.md) performs those explicit initial writes.

| Studies | Lift orders | Terms per scalar seed | Strategies | Trials per study |
|---|---|---:|---|---:|
| Protected-code cases | 3, 5, 7 | 2 | `random`, `mutate` | 6 |
| Zero-logical control | 5 | 1 | `random` | 3 |

All cases use seed `271828`, restart interval 3, the odd-cyclic `crt` parameter backend, and stored distance settings `max_weight=0`, `max_candidates=0`. The one-term seeds are invertible cyclic shifts, so both check ranks equal the lift order and \(k=0\). These cases were specified analytically, not selected after observing a search result.

Every one of the 39 saved trials is audited under two policies: an ordinary shared exclusion-production allowance of 100,000 steps and an allowance of zero. Other default assessment bounds are retained and recorded, including axis 128, packed payload 2,000,000 bits, separate rank/basis/exclusion payload ceilings of 8,000,000 bits, and 100,000 coefficient indices. Execution and independent inspection have their own policies. Zero exclusion-production work does not disable rank checking, upper-witness preparation, or verification.

The strategies exercise saved proposal lineage and caching; this is not a comparison of optimization quality. The studies deliberately store weak initial distance intervals, and auditing them is additional work under a different analysis policy. No audit result feeds back into the completed proposal sequence. All trials, cache hits, refusals, contradictions, and exceptions are retained rather than selecting only improved cases.

## Independent finite-set oracle

For every distinct construction description, an external validation path builds explicit X/Z row spans by XOR closure, without calling native rank, row reduction, nullspace, or distance algorithms. It then enumerates physical supports in increasing weight until finding a vector in the opposite-check kernel but outside the same-sector span. If no such vector exists, it exhausts all nonzero supports and returns `no_logicals`.

This oracle is capped at 14 physical qubits, at most \(2^{14}-1\) supports per sector, and bounded native construction sizes. Results are cached by exact construction fingerprint, not by code-equivalence class. It checks the fresh intervals and the jointly checked intervals from **both** audit arms: each interval must contain the oracle distance, and each exact assertion must equal it. Rank/dimension and source identities are compared too.

The oracle's work is outside every audit budget and is reported separately. Its rank and distance calculations are independent of the audited algorithms; it still shares the native construction decoder/lowering. The audit separately checks that lowering against the regular action. This is not an end-to-end formalization or a claim of two wholly independent software implementations.

## Observed results

The measured package and driver are recoverable from commit `8c425bd`. The campaign used CPython 3.12.12, package source hash `ff93a0c495243627aea67c8d2c8e4b542fc1b082ba8c45b04a7c288668c69097`, and driver hash `8c9fdac583e663462473f74a72d72872890feea4f65dce93c65a73e24c7b3b23`. The source/runtime remained stable throughout the run.

| Measure | Ordinary audit | Zero-exclusion audit |
|---|---:|---:|
| Trials with comparable checked parameters | 39 | 39 |
| Top-level `consistent` outcomes | 39 | 39 |
| Exact finite sector intervals | 72 | 0 |
| Fresh sector intervals narrower than saved intervals | 72 | 2 |
| Exact full Pauli distances | 36 | 0 |
| Bounded full Pauli distances | 0 | 36 |
| Confirmed zero-logical trials | 3 | 3 |
| Exclusion-production proxy steps, total | 13,893 | 0 |
| Recorded exclusion attempts | 144 | 72 |

Every ordinary finite sector comparison was a `checked_refinement`. In the zero-exclusion arm, the 72 finite sector comparisons comprised 55 `same_interval`, 15 `witness_supported`, and two fresh upper-bound refinements; both arms also had six `no_logicals` sector outcomes. The two fresh refinements narrowed only upper bounds and did not resolve exact distances. The fifteen saved-witness improvements are not counted as fresh-assessment improvements.

For the first predeclared trial (`lift_3_random`, trial 0), both saved sector intervals were \([1,2]\). Ordinary auditing established \([2,2]\) in both sectors. Zero-exclusion auditing retained \([1,2]\). Both records are consistent with the saved claims, but only the first establishes exact distance. No outer `unresolved` status occurred in this particular campaign; all 36 positive-logical zero-budget results nevertheless retained unresolved **minimum distances** as bounded intervals.

The 39 trials contained five within-study cache hits and 34 cached evaluations. Across studies there were 28 distinct construction descriptions. The independent oracle tested 9,548 supports in total, including exhaustive no-logical checks. Every available fresh and jointly checked interval contained its oracle value, and every exact claim agreed. Repeated/cached constructions are correlated observations, not independent statistical samples.

## Controls, integrity, and interpretation

Two predeclared controls use a disposable SQLite backup of the monomial study:

* Changing `parameters.k` from zero to one in trial 0's cached evaluation produced `contradiction`. The original study and construction were unchanged. The audit also identified the saved dimension-identity inconsistency.
* Requesting missing trial 999 retained a `StudyTrialNotFound` error with no mathematical claim.

The script fingerprints every original database and any SQLite sidecars before and after auditing and control-copy creation. All seven original byte states were unchanged. The auditor opens read-only snapshots; byte equality is an additional observation, not a substitute for that access contract or a guarantee about unrelated concurrent writers.

The final JSONL contains 116 rows: seven generation summaries, 28 oracle records, 78 ordinary/zero-budget audits, two controls, and a summary. Raw trials, comparisons, oracle outcomes, database hashes, policies, and failures remain in ignored output storage. Unexpected outcomes or provenance/integrity failures make the driver return nonzero **after** emitting the collected observations. The controls are labeled synthetic corruption/input cases, not discovered defects in the generator.

These finite results demonstrate that saved coarse bounds can acquire stronger independently checked evidence without rewriting a study. They do not show a faster audit, a better proposal strategy, a new code, a threshold, or scalability beyond the declared small instances. No LLM proposal policy was evaluated.
