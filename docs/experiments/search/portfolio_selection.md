# Searching with cyclic portfolio evidence

[Documentation](../../README.md) / [Experiments](../README.md) / [Search](README.md)

A portfolio study selects finite scalar cyclic constructions using independently inspected distance bounds. The [cyclic portfolio](../../constructions/cyclic/distance/portfolio.md) can finish an assessment on the polynomial seeds or expand a normalized component. The study itself does not need a binary matrix to compute the score.

## Run, resume and audit

```sh
mkdir -p output
db=output/portfolio-example.sqlite
qeclang portfolio-study run "$db" --lift 11 --terms 2 --strategy mutate --seed 17 \
  --restart-interval 4 --max-total-steps 100000 --max-axis 0 --trials 7
qeclang portfolio-study run "$db" --lift 11 --terms 2 --strategy mutate --seed 17 \
  --restart-interval 4 --max-total-steps 100000 --max-axis 0 --trials 20
qeclang portfolio-study summary "$db"
qeclang portfolio-study trial "$db" --trial 0
qeclang portfolio-study audit "$db" --max-axis 0
```

The second invocation brings the **total** to 20 proposals. A change in construction policy, budget, source revision as identified by the package hash, or Python runtime requires a separate database. SQLite commits each trial, its new evaluation if any, and its counters in one transaction. An uncommitted attempt can be retried, and any work spent before rollback is outside the committed totals.

The two-term example is useful for testing cache reuse without allocating a single physical row. To exercise other methods, choose four terms and set a per-assessment `--max-steps`. The proposal stream uses `--seed`. A separate `--region-seed` sets the physical witness search stream. Use `--max-axis 0` on production to restrict the portfolio to symbolic evidence. The same switch on audit refuses stored graphs that require physical inspection.

## What gets scored

Every trial records its raw proposal and any parent trial. With `--identity affine`, the normalizer uses a common invertible multiplier and independent shifts of the two seed supports. It verifies the action before accepting a representative. With `--identity description`, the proposal itself is the assessment subject. These policies recognize different amounts of redundancy. Neither classifies arbitrary code equivalence or novelty.

Each new representative gets at most the smaller of the per-assessment production cap and the remaining study allowance. The resulting workflow is inspected before a score can enter the search. A score stores the full portfolio receipt, including any verified prefix. The selected interval refers to the representative. Reuse across equivalent raw descriptions requires the recorded action. Measurement behavior cannot be inferred from a distance score.

For a positive-dimensional code the objective is

```text
[k, distance_lower_bound, -maximum_check_weight, -maximum_site_degree]
```

For scalar seeds A and B, each translated row has `|A| + |B|` entries across distinct blocks. In each block a site has the same total degree across X and Z checks. Both locality quantities can therefore be read directly from the canonical binary supports. Independent rank and distance evidence is still required.

The historical frontier uses coordinatewise dominance. Mutation chooses the highest distance lower bound, then the largest dimension, then the lowest check weight and degree, then the earliest first evaluation. An overlapping distance interval does not prove strict superiority. A changed parent or an improved certificate alone does not establish a better code.

Repeated proposals reuse the first stored score for their representative, including any refusal. Cache hits do not spend additional portfolio production steps. Zero logical dimension, missing evidence and storage refusals remain ineligible. `--max-evaluations` caps distinct fresh assessments. `--max-score-bytes` limits the retained proof of one evaluation. An oversized score becomes an ineligible storage record with its original production charge. If even that record cannot fit, the transaction stops before the evaluation.

## Accounting and trust

The [held-out comparison](portfolio_validation.md) separates scored intervals from independently reassessed final distances.

`production_steps` sums charged portfolio attempts. These work units include attempted searches whose proof was discarded. They exclude proposal generation, affine normalization, serialization, workflow execution and inspection. A study with no production work left can still record proposals and unscored refusals. Database storage limits count canonical JSON in trial payloads, representative manifests and scores, excluding SQLite pages, indexes and fixed metadata.

`summary` and `trial` read historical records. `audit` opens one read-only snapshot and regenerates each proposal, affine decision, cache transition and selected parent. It checks each fresh score under independent reader limits, reconciles the stored objective and work, and returns the best parent only after the complete trajectory passes. The reader accumulates verification work, selected input bytes, symbolic and physical artifact costs, and proposal-domain sizes across trials. The original search is not repeated. Historical spend checks test consistency of declarations and retained evidence. They cannot certify elapsed time or authenticate discarded attempts.

The study protocol uses `qeclang.cyclic_portfolio_study.v1`. Its counters cover a different set of operations from the [earlier exclusion studies](checked.md). Each command rejects databases belonging to the other protocol. The Python API is in `qeclang.experiments.portfolio_study`.
