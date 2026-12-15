# Certifying a maximum distance over a cyclic domain

[Documentation](../../README.md) / [Constructions](../README.md) / [Divisor domains](README.md)

The [order-24 example](../../../examples/domains/a3_divisor.json) specifies two weight-four syndrome polynomials, each divisible by `1+x³` and containing a constant term. There are 182,329 ordered pairs. Their maximum quantum distance is **eight**. The common ceiling applies to the entire domain. A single member with a verified lower bound of eight proves attainment.

## Run the search

```sh
mkdir -p output
spec=examples/domains/a3_divisor.json
qeclang cyclic-domain optimize "$spec" --seed 104729 > output/a3-search.json
qeclang cyclic-domain inspect-optimum "$spec" output/a3-search.json
```

The [fixed experiment](optimum_validation.md) found index 180505 on trial nine. To name a construction directly, supply the zero-based index. The following example uses the published A3 member and saves just the proof.

```sh
qeclang cyclic-domain optimize "$spec" --index 29973 --format proof > output/a3-proof.json
qeclang cyclic-domain inspect-optimum "$spec" output/a3-proof.json
```

The full search result has a `proof` field, a trial list and the reported resource allowances. An optimal result exits with code zero. A valid bounded result returns two. With `--format proof`, a retained proof of either kind exits with zero. The mathematical inspector accepts the full search or a standalone proof. Inspecting the search checks consistency of its index and accounting fields. The `history_verified` flag stays false. Proving an optimum does not require replaying the sampling history.

## Combine existing evidence

Three independently checked inputs suffice.

```sh
qeclang cyclic-domain select "$spec" 29973 > output/a3-choice.json
qeclang cyclic-domain select "$spec" 29973 --format construction > output/a3-lift.json
qeclang cyclic-domain bound "$spec" > output/a3-ceiling.json
qeclang cyclic-portfolio run output/a3-lift.json > output/a3-member.json
qeclang cyclic-domain combine "$spec" output/a3-choice.json output/a3-ceiling.json \
  output/a3-member.json > output/a3-combined.json
qeclang cyclic-domain inspect-optimum "$spec" output/a3-combined.json
```

The verifier checks the [population and lexicographic rank](indexing.md), the [common ceiling](distance.md) and the [individual portfolio](../cyclic/distance/portfolio.md) against the same specification and original ordered lift. A member with zero logical qubits is ineligible. The positive-dimensional member establishes that the maximization set is nonempty.

Let the member interval be [l,u] and the common ceiling be b. The maximum is in **[l,b]**, while the member is in **[l,min(u,b)]**. The proof has `status=optimal` and a finite `maximum` only when l equals b. The fields `member_lower`, `member_upper` and `member_distance` refer to the chosen construction. An exact value for that member alone cannot lower b. If the domain ceiling improves the member's upper bound to l, the same proof settles both.

## Search policy and limitations

The algorithm samples distinct pair indices using a partial Fisher–Yates shuffle. It stores only the touched entries of the permutation. Higher member lower bounds take priority, then larger k, then earlier occurrence. A proposed improvement replaces the incumbent only after all three proofs pass. The search terminates on a matching ceiling, the requested index, domain exhaustion, the trial limit or the production ceiling. An interrupted assessment cannot erase the previous verified proof.

The defaults allow 16 trials, 150,000 portfolio production steps per member and 1,000,000 across the search. `--seed` controls the domain draws and `--region-seed` the regional search within each code. Independent limits cover index preparation, the common ceiling, membership charts and verification. These costs are separate from `production_steps`. `--max-axis 0` prevents binary expansion. A higher verification ceiling can be required to check a retained physical branch proof.

`empty` requires a verified zero population. `unavailable` means that this rule did not supply a common ceiling. `no_incumbent` reports no admitted positive-dimensional member among the trials. `budget_exhausted` can also explain missing evidence. These outcomes do not assign distance zero. Even with all indices sampled, the retained single-member proof only derives a global upper bound from the common word. Stronger claims based on complete coverage require separate evidence.

The Python entry points are `optimize_cyclic_domain`, `check_domain_search`, `certify_domain_optimum` and `check_domain_optimum` in `qeclang.experiments.domain_optimum`.

Use the [affine cover](coverage.md) when a domain-wide upper bound requires separate assessments of multiple representatives.
