# Comparing distance policies on six generalized bicycle codes

[Documentation](../../../README.md) / [Constructions](../../README.md) / [Cyclic quotients](../README.md) / [Distance](README.md)

The [cyclic portfolio](portfolio.md) independently verified distances 8, 8, 9 and 15 for A2, A3, A4 and A6. A1 and A5 remained open. A policy starting physical search immediately after chart construction reached the same endpoints on all six inputs. The cost of obtaining those endpoints depended on the search schedule.

## Experiment

The fixed inputs use the [ordered first columns](../validation.md) of A1–A6 from [Panteleev and Kalachev, Appendix B](https://arxiv.org/pdf/1904.02703#page=20). The workflow inspector checked every reported rank and distance claim. A separate physical oracle constructed both check matrices from the first columns, recomputed the ranks and examined the closed supports through weight three. Higher exclusions rely on the independently regenerated [branch coverage](../../../analysis/distance/syndrome_branch.md). This experiment reproduces finite parameters. It supplies no new family or formal Lean theorem.

Every policy received a ceiling of 15,000,000 producer steps on each source.

- **Symbolic** disabled binary lowering. It used chart coordinates, low-weight exclusion, synthesis probes and orbit admission.
- **Physical** used the chart for dimension and a first witness. It disabled symbolic exclusions, synthesis probes and orbit search before proceeding to physical regions and branching.
- **Automatic** enabled all stages. The symbolic and physical stages shared the same ceiling.

The regional policy sampled 16 sets of sites from a pseudorandom stream restarted at seed 104729 on each code. Pilot experiments on these examples informed the seed, region size and schedule. This comparison is exploratory. Independent inputs would be required to assess generalization. The literature distances were comparison metadata and supplied no search stopping rule.

## Outcomes

| Code | n | k | Symbolic interval | Physical and automatic interval | Automatic exclusion through | Automatic upper witness |
|---|---:|---:|---:|---:|---:|---:|
| A1 | 254 | 28 | [4,82] | [12,38] | 11 | 38 |
| A2 | 126 | 28 | [4,20] | **[8,8]** | 7 | 8 |
| A3 | 48 | 6 | [4,8] | **[8,8]** | 7 | 8 |
| A4 | 46 | 2 | [4,12] | **[9,9]** | 8 | 9 |
| A5 | 180 | 10 | [4,57] | [13,19] | 12 | 19 |
| A6 | 900 | 50 | [4,33] | **[15,15]** | 14 | 15 |

On A2, A3 and A4 the first sampled region already contained a witness of the final upper weight. For A6 the first weight-15 witness occurred in the twelfth region. The final A6 depth-14 exclusion visited 123,070 supports and spent 5,719,156 production units. The reader regenerated the required branches, checked all stabilizer leaves and verified that the ordered CSS rows implement the original seeds. The cyclic isometry makes one Z-sector proof sufficient for full Pauli distance.

On A1 the automatic depth-12 attempt spent 9,301,632 additional units before refusal. The last complete depth was 11. For A5 the corresponding depth-13 attempt spent 4,804,175 units after completing depth 12. Neither interrupted traversal supplied a global exclusion. The resulting intervals are wider than the [literature intervals](../validation.md).

## Costs

| Code | Symbolic production | Physical production | Automatic production | Automatic reader exclusion steps | Automatic receipt bytes |
|---|---:|---:|---:|---:|---:|
| A1 | 27,871 | 14,999,998 | 15,000,000 | 4,210,237 | 44,295 |
| A2 | 11,781 | 214,246 | 208,770 | 54,223 | 31,184 |
| A3 | 5,499 | 143,395 | 133,897 | 68,796 | 26,301 |
| A4 | 4,422 | 417,812 | 485,344 | 335,010 | 27,583 |
| A5 | 18,838 | 15,000,000 | 14,999,998 | 7,616,516 | 34,682 |
| A6 | 125,711 | 12,665,812 | 12,736,192 | 6,092,256 | 117,650 |

Automatic selection saved production work on A2 and A3. On A4, the physical policy visited depths 2, 4, 6 and 8, while the automatic policy visited 5, 7 and 8. The additional depth-seven proof cost more than the earlier small layers saved. A6 also required more work under automatic selection. The exclusion column covers only one part of independent inspection. The receipt includes the full program, run, limits and attempt reports. These heterogeneous charge totals cannot establish a wall-clock speedup.

## Reproduction

```sh
mkdir -p output
PYTHONPATH=src python scripts/benchmark_cyclic_portfolio.py > output/cyclic-portfolio.jsonl
```

Use `--smoke` for A2, A3 and A4. Both modes also check an orbit proof on a shifted direct sum, a transition refusal retaining the chart-only parent interval, a repeated binomial, a zero-dimensional construction and a zero-work refusal. The frozen full run at `c597ed6` passed 18 source assessments, six matched comparisons and five controls on CPython 3.12.12. The output includes method-specific attempt histories, canonical receipt lengths, stage timings, reader charges, policies and source hashes.
