# Testing bounded refinement on fresh errors

[Documentation](../../README.md) / [Experiments](../README.md) / [Order 63](README.md)

The question is whether the [branch policy](../../decoding/branch.md)
changes whole-block recovery relative to BP with OSD0. Use the same
two 126-qubit presentations and the same physical model as in the
[earlier comparison](decoding.md). The [protocol module](../../../scripts/branch_study/protocol.py)
fixes the constants and controls.

## Pilot

The 5% comparison at seed 2097611 informed both the method and the
choice of radius. Search only sectors that invoked OSD0, with 1,024
visited supports per sector. Choose a common radius by the largest
combined number of recoveries gained minus recoveries lost on the two
codes. Break a tie with the smaller radius. The [pilot](../../../scripts/branch_study/pilot.py)
checks the stored trial data and tests the new residuals against the
stabilizer row spaces.

| Radius | A2 net recoveries | Distance-ten net recoveries | Sum |
|---:|---:|---:|---:|
| 6 | 13 | 10 | 23 |
| 7 | 36 | 48 | 84 |
| 8 | 84 | 102 | 186 |
| 9 | 88 | 106 | 194 |

The selected radius is nine. None of these pilot comparisons lost a
previously successful recovery. These are exploratory results. Exclude
all pilot observations from inference.

## Held-out comparisons

Draw exactly 2,000 independent site-depolarizing Pauli errors at each
of p = 0.05 (seed 4021031) and p = 0.07 (seed 4021033). Apply each error
in the same physical order to four combinations of code and policy.
Measure perfect-syndrome block failure for both A2 and the distance-ten
code, each with its original decoder and with the refinement.

Both policies use independent binary sectors, component prior 2p/3,
parallel normalized min-sum with scale 0.8, zero damping, clipping at
50 and 30 iterations, and an 8,001-bit OSD0 solve budget. The refinement
attempts the minimum-weight search after an OSD0 result. Replace that
result only on a strict Hamming weight improvement. Keep the original
on ties, completed exclusions through weight nine and node exhaustion.
The per-sector search payload allowance is 19,726 bits.

At each p estimate four paired block-failure differences.

1. Refined minus original on A2.
2. Refined minus original on the distance-ten code.
3. Distance-ten minus A2 under the original policy.
4. Distance-ten minus A2 under the refined policy.

Use 99.4% [discordant-cell intervals](../memory/paired.md) for each
difference. By the union bound the chance of missing at least one of the
eight differences is at most 8 × 0.006 = 0.048 under the sampling model.
This permits arbitrary dependence among the comparisons. Report
individual paired counts even for effects with unresolved sign. Report
search terminations, nodes and decoder process CPU times descriptively.

## Controls and reproduction

The original and refined decoder implementations run separately. Their
underlying BP and OSD0 results must agree on every sector. A fixed
six-site control must reproduce the original logical failure at a
zero-node cap and recover the error at the selected cap. Recheck each
recorded trial by direct row-space reduction and replay BP and branch
decisions separately. Require identical physical streams across codes.
Any missing or rejected correction, invalid transcript, changed source
or incomplete condition invalidates the whole run. No condition can
drop failed trials.

Use the [original campaign](decoding.md#reproduce-and-inspect) for the
pilot. The held-out run needs only the checked-in sources and manifests.
From the repository root, use a fresh directory for generation.

```sh
mkdir -p output
export PYTHONPATH=src:scripts
python -m branch_study.pilot output/order63-decoding.jsonl output/order63-decoding \
  > output/branch-pilot.json
run=output/branch-study
python -m branch_study --output-dir "$run" > "$run.jsonl"
python -m branch_study --inspect --output-dir "$run" > "$run-replay.jsonl"
```

On Windows use the platform path separator between `src` and `scripts`.
For a short test append `--smoke` to both held-out commands and use a
separate directory. Smoke runs use disjoint seeds and eight shared
errors at each p. The optional `--workers` selects one, two or four
processes. Conditions can finish in any order. Compare the final
`comparisons` arrays and require `valid_campaign` in each summary.
The inspector recomputes these records from the transcript directory.
Reported timings are outside the replay guarantee.
