# Automatic distance analysis of a cyclic lift

[Documentation](../../../README.md) / [Constructions](../../README.md) / [Cyclic quotients](../README.md) / [Distance](README.md)

The cyclic portfolio builds and executes a proof program for a scalar binary cyclic lift. Its evidence can include polynomial identities, low-weight exclusions, chart representatives, orbit minima, spatially restricted logical searches and complete branch exclusions. The automatic policy established `[[126,28,8]]` on the [A2 manifest](../../../../examples/constructions/generalized_bicycle_a2.json).

## Reproduce A2

```sh
mkdir -p output
source_file=examples/constructions/generalized_bicycle_a2.json
qeclang cyclic-portfolio run "$source_file" > output/a2-portfolio.json
qeclang cyclic-portfolio inspect "$source_file" output/a2-portfolio.json
```

The result contains the ordered attempts, total production steps, proof program, run and selected output node. The inspector checks the saved evidence under its own resource limits. It does not rerun the regional search or trust a producer's distance summary. Exit code 2 on production can accompany a valid `bounded` result. Inspect the JSON status. Successful inspection returns `checked` and puts the mathematical status in `result_status`.

To work without binary expansion, set `--max-axis 0`. The remaining A2 interval is `[4,20]`. To inspect a single retained proof graph in the [workflow tools](../workflows.md), extract the `program` and `run` fields from the same receipt. The CLI also supports `--format program` and `--format run` on new production calls.

## Selection rules

1. A monomial seed forces full check ranks. Two empty seeds give a free code. Two binomial seeds admit an exact [period-lattice proof](../../binomial/distance.md). These direct rules need no quotient chart.
2. For other inputs, normalize [repeated summands](../direct_sum.md) when transport and comparison budgets allow it. The graph keeps a parent claim after every retained component improvement. If the direct lift already coincides with its normalized child, the identity needs no transport.
3. The [polynomial chart](../coordinates.md) gives the ranks and logical dimension. A positive-dimensional chart gives a first upper bound at Z coordinate `(0,1)`. The portfolio applies [exclusions through weight three](low_weight.md) and probes both sectors at up to four distinct coordinate pairs each. The lighter of a closed logical and its verified opposite-sector partner supplies an upper bound.
4. The orbit stage considers the minimum circular span of the taps in each physical block. It skips an oversized span or a class space too large for the orbit allowance. At order `L`, at most `m` orbits cover at most `m L` classes. This necessary condition for full coverage is only a scheduling test. A partial orbit search can still improve the upper bound.
5. If an interval remains open and the physical shape and comparison budgets allow it, expand only the selected lift. The Z-sector regional search samples up to 16 sets of `min(n, rank_x + 9)` sites without replacement within each set. It enumerates at most 511 nonzero restricted-kernel vectors per region. The seed is recorded once under `limits.physical.seed`. Every retained witness must pass the full physical check.
6. The [sparse branch search](../../../analysis/distance/syndrome_branch.md) uses simultaneous translation of both blocks. Starting at the next unexcluded weight, it requests up to two new layers per call until that weight reaches ten, then one layer at a time. It stays below the current upper witness and within the requested depth. A found logical can lower the next request. The program retains the strongest completed exclusion and any improving upper witness.

An exact interval or zero logical dimension terminates the scientific search. An upper witness from a restricted region gives no global lower bound. The inspector checks the expansion against **all ordered physical rows** before accepting an exclusion or a physical interval on the lift. The scalar cyclic sector isometry then permits a single verified sector bound to constrain the Pauli distance. [Proof](../../../../report/sections/cyclic_quotient/portfolio.tex).

## Budgets and partial evidence

| Setting | Default | Scope |
|---|---:|---|
| `--max-steps` | 15,000,000 | Total producer work, including discarded attempts |
| `--max-layer-steps` | 2,000,000 | Chart recheck and structural exclusion work, allocated half to each |
| `--max-probes` | 8 | Logical synthesis requests |
| `--max-orbit-work` | 2,000,000 | Algebra, candidate scans, rotations, transitions, state visits and span preflight |
| `--max-span` | 6 | Largest trellis window admitted for an orbit search |
| `--max-region-steps` | 4,200,000 | Total sampled-region work, including site sampling |
| `--regions`, `--max-region-candidates` | 16, 511 | Number of regions, kernel vectors per region |
| `--max-through` | 15 | Maximum physical exclusion depth |
| `--max-axis`, `--max-matrix-bits` | 1,024, 8,000,000 | Caps on packed dimensions and workspace estimates |
| `--max-exclusion-verify-steps` | 20,000,000 | Shared exclusion verification allowance per execution or independent inspection |

The producer adds heterogeneous work counters. The expansion stage charges the number of X/Z check pairs and the ordered lift comparison units. The arithmetic total is a reproducible scheduling convention. JSON processing, hashing, Python object overhead, actual elapsed time and verification work are separate. The `steps` field must reconcile with the reported attempts. Claims about historical effort and the choice of search trajectory remain outside mathematical verification.

The stages retain evidence differently.

- A production limit can leave a completed workflow with a bounded result. A search that could not finish the next exclusion retains the previous completed layer.
- An execution refusal can leave an inspectable prefix. The selected node is the last completed advertised parent output. On A2, accepting the weight-eight upper before a failed depth-seven import retains the checked upper. Only the strongest physical exclusion is submitted, so this failure can leave only the symbolic lower endpoint.
- A stricter independent reader can refuse the whole receipt. No scientific claim is returned from an incomplete inspection. In a standalone workflow invocation, prefix admission requires `--allow-prefix`.
- If there is no retained parent result, both endpoints and the distance remain null. This differs from `no_logicals`, which requires a verified zero logical dimension.

Python users can call `certify_cyclic_portfolio` and `check_cyclic_portfolio` in `qeclang.experiments.cyclic_portfolio`. Use `CyclicPortfolioLimits` to supply separate physical, program and execution policies. The reader accepts independent `program_limits` and `limits`. A new binary comparison or archive retrieval may require a higher exclusion-verification ceiling than the ordinary workflow default. The [comparison study](portfolio_validation.md) gives measured work.
