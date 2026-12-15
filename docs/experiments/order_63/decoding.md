# Decoder comparison at 126 physical qubits

[Documentation](../../README.md) / [Experiments](../README.md) / [Order 63](README.md)

The [distance-ten code](optimum.md) encodes 30 logical qubits. The
[A2 presentation](../../constructions/cyclic/coordinates.md) encodes 28 and has
[verified distance eight](../../constructions/cyclic/distance/portfolio_validation.md).
Both have 63 checks per sector, ten sites per check and five checks of
each type per site. With the same BP and OSD0 decoder settings, **the
experiment did not resolve which code has lower block failure
probability** at any of the four noise levels.

## Fixed experiment

The [driver](../../../scripts/benchmark_order63_decoding.py) and
[inspector](../../../scripts/inspect_order63_decoding.py) were frozen at
`010977e` before primary sampling. At each probability, 2,000 independent
depolarizing errors were applied to both blocks in the supplied physical
site order. The source is A2 and the target is the distance-ten code.
Every arm uses its own perfect syndrome and its own logical frame.
See [matched decoding](../memory/matched.md) for the trial contract.

Each binary sector uses prior 2p/3, parallel normalized min-sum with
scale 0.8, zero damping, log-likelihood ratio clipping at 50 and up to
30 iterations. A sector failing to converge gets order-zero ordered
statistics decoding (OSD0) with an 8,001-bit augmented solve budget.
The policy ignores X/Z correlations. No trials are discarded.

| Physical p | Seed | Both succeed | Target only fails | A2 only fails | Both fail |
|---:|---:|---:|---:|---:|---:|
| 0.01 | 2097593 | 2,000 | 0 | 0 | 0 |
| 0.03 | 2097599 | 1,972 | 15 | 7 | 6 |
| 0.05 | 2097611 | 1,743 | 68 | 58 | 131 |
| 0.07 | 2097623 | 1,170 | 143 | 122 | 565 |

All block failures were syndrome-consistent logical failures. There
were zero decoder refusals or rejected corrections. Each marginal column
below gives a percentage and an approximate 98.75% Wilson interval. The
last column gives the paired difference in percentage points. The
conservative 98.75% [paired intervals](../memory/paired.md) yield at
least 95% simultaneous coverage for the four differences by the union
bound under independent sampling within each condition. Bounds round
outward to two decimals.

| Physical p | A2 failure % | Target failure % | Target − A2 (pp) |
|---:|---:|---:|---:|
| 0.01 | 0 [0, 0.32] | 0 [0, 0.32] | 0 [−0.29, 0.29] |
| 0.03 | 0.65 [0.32, 1.28] | 1.05 [0.61, 1.80] | +0.40 [−0.74, 1.54] |
| 0.05 | 9.45 [7.94, 11.22] | 9.95 [8.40, 11.75] | +0.50 [−2.17, 3.16] |
| 0.07 | 34.35 [31.75, 37.05] | 35.40 [32.77, 38.12] | +1.05 [−2.74, 4.83] |

Both 64-pair identity controls at p = 0.05 agreed shot by shot on
syndromes, corrections, residuals, iterations and terminations. The
A2 control had five joint failures and the target control had six.

## Where the decoder failed

The table counts failures over trials in each group. A block enters the
OSD0 group if either sector invoked the fallback. These groups are
selected by convergence and differ between codes. They do not estimate
the causal effect of enabling OSD0.

| Physical p | A2 both BP | A2 any OSD0 | Target both BP | Target any OSD0 |
|---:|---:|---:|---:|---:|
| 0.01 | 0/2,000 | — | 0/2,000 | — |
| 0.03 | 1/1,980 | 12/20 | 1/1,975 | 20/25 |
| 0.05 | 8/1,792 | 181/208 | 2/1,768 | 197/232 |
| 0.07 | 18/1,276 | 669/724 | 8/1,248 | 700/752 |

At p = 0.05, trial 1,799 (zero-based) on the target has Y errors at sites
39 and 107 and Z errors at 38, 110, 120 and 122. The X component was
corrected in one iteration. The Z component exhausted 30 iterations.
OSD0 returned a weight-24 correction for six Z flips, leaving the
weight-24 Z residual `0x424081c000081800008334100011d88`. The closed
X word `0x8eb138b01ec87` overlaps it on nine sites. This odd pairing
directly demonstrates a nontrivial logical error.

The [bounded syndrome search](../../decoding/branch.md) recovers this
particular error. A separate meet-in-the-middle check proves that the
weight-six Pauli is the unique lightest correction for its syndrome.
A [separate held-out study](branch_results.md) evaluates the refinement
on fresh errors for both codes.

Across the four samples, the lightest observed failure on either code
had site weight six. There were no observed failures among the 3,198
A2 errors of site weight at most three or the 3,949 target errors of
site weight at most four. These are sample counts. The decoder has no
proved guarantee over either entire radius. Error rates, logical
dimensions and presentations are fixed here. Per-logical performance,
thresholds and circuit-level fault tolerance require different studies.

## Reproduce and inspect

From the repository root use a fresh output directory. For a smoke run
append `--smoke` to **both** commands. It uses disjoint seeds and
eight trials per condition.

```sh
mkdir -p output
run=output/order63-decoding
PYTHONPATH=src python scripts/benchmark_order63_decoding.py \
  --output-dir "$run" > "$run.jsonl"
PYTHONPATH=src python scripts/inspect_order63_decoding.py \
  "$run.jsonl" "$run" --replay-all > "$run-inspected.json"
```

Require exit status zero, a final `valid_campaign` value of true and
inspection status `checked`. The campaign logs sources, presentation
digests, full decoder configurations, stream and transcript hashes,
call counts, sector terminations, iteration totals and elapsed times.
The independent reader regenerates each Pauli and checks recorded
corrections by packed row-space reduction. The inspector recomputes the
effect intervals, verifies the controls and obtains dual logical
witnesses for the lightest observed failures. With `--replay-all` it
also reruns the decoder for both arms of every comparison and checks
the exact corrections and sector terminations. Without that flag it
re-decodes just the selected failure examples. Timings and execution
provenance remain descriptive.
