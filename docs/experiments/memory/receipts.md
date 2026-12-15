# Replayable CSS memory comparisons

[Documentation](../../README.md) / [Experiments](../README.md) / [Memory](README.md)

Use `memory-pair` when a comparison needs a small, independently
replayable result. Two ordered CSS presentations and an explicit
experiment request determine the paired physical errors and both decoder
policies. The receipt retains counts, the first block discordance and
commitments to the full trace. Checking it costs a fresh simulation.
The same request and receipt can appear in a [typed workflow](../../workflows/memory.md)
alongside dimension and distance evidence.

## Run and verify

The following compares two decoders on the same [distance-ten
construction](../order_63/optimum.md). To compare codes, replace one
of the two inputs with an equal-length presentation. Either input can
be a positive CSS record or a scalar cyclic construction.

```sh
mkdir -p output
code=examples/constructions/cyclic_126_30_10.json
request=examples/memory_pairs/order63_refinement.json
qeclang memory-pair run "$code" "$code" "$request" > output/measurement.json
qeclang memory-pair inspect "$code" "$code" "$request" output/measurement.json
```

Check the exit code and require `status = verified` on inspection.
`statistics.difference_target_minus_source` is the change in block
failure probability. A negative estimate favors the target. The paired
counts `n01` and `n10` record failures unique to the target and source
respectively. For a fast example on a different family, use

```sh
qeclang export --code toric --size 5 output/toric.json
request=examples/memory_pairs/toric_refinement.json
qeclang memory-pair run output/toric.json output/toric.json "$request" > output/toric-receipt.json
qeclang memory-pair inspect output/toric.json output/toric.json "$request" output/toric-receipt.json
```

The Python API also accepts packed `CSSCode` objects created by other
constructors. Each ordered input retains its own logical dimension.

```python
from qeclang.constructions import toric
from qeclang.experiments.memory_pair import check_memory_pair, run_memory_pair
from qeclang.workflow.json_input import load_json

code = toric(5)
request = load_json("examples/memory_pairs/toric_refinement.json")
receipt = run_memory_pair(code, code, request)
checked = check_memory_pair(code, code, request, receipt)
assert checked["status"] == "verified"
```

## Request format

Every field in [this example](../../../examples/memory_pairs/order63_refinement.json)
is required. Reject unknown fields, duplicate keys, floating-point
substitutes for integers and booleans in numeric fields.

| Field | Meaning |
|---|---|
| `schema` | `qeclang.memory_pair.v1` |
| `probability_ppm` | Site-depolarizing probability in parts per million, 0–1,000,000 |
| `confidence_ppm` | Paired interval confidence in parts per million, 1–999,999 |
| `trials`, `seed` | Positive fixed trial count and unsigned 63-bit seed |
| `iterations` | Maximum parallel BP iterations per sector |
| `osd_bits` | Per-sector cap on the augmented OSD0 solve |
| `source`, `target` | Each is null for BP with OSD0, or an object with `max_weight` and `max_nodes` for bounded postprocessing |

The [matched physical model](matched.md) uses identical
depolarizing errors in supplied site order, with perfect syndromes.
The native BP policy uses component prior 2p/3, normalized min-sum scale
0.8, zero damping and clipping at 50. The [branch policy](../../decoding/branch.md)
preserves converged sectors. After a stall it can replace OSD0 on strict
weight improvement or supply a correction if OSD0 exceeds its bit cap.
A refusal in either sector counts as a decoder failure for the block.
An accepted correction with a nontrivial residual is a logical failure.
Both contribute to the block failure probability.

## What is checked

The `qeclang.memory_pair_receipt.v1` record binds presentation
fingerprints, the complete request, dimensions, resource proxies, error
stream digest, decision trace digest, sector counters, the full outcome
table and the first success-versus-failure example. The canonical
receipt has no floating-point values. Changing a local admission limit
that still admits the same experiment leaves the receipt unchanged.

The producer samples with Python's seeded `Random`, checks accepted
syndromes and classifies residuals with two complete logical frames. The
reader uses the externally supplied request, draws the stream again
and reconstructs each decision from the native BP and branch solvers
separately. It independently checks syndrome and correction words,
recomputes outcomes by packed row-space reduction, and requires equality
of the complete canonical record. The [trace](../../../src/qeclang/experiments/memory_pair/trace.py)
includes BP terminations, proposed words, iterations, branch decisions
and work counters even for trials where both decoders succeed.

A receipt digest identifies content. It does not authenticate the
producer or prove that an experiment was run at a particular time.
The native numerical kernels are shared between production and replay.
An environment change affecting sampling, floating-point hard decisions
or iteration counts can cause replay to disagree. Record the source
revision and Python runtime for reproducible studies. The checker derives
[paired intervals](paired.md) locally after verification.

## Resource limits

Both API calls take an optional `limits=MemoryPairLimits(...)`. The CLI
exposes the same caps with hyphenated names plus file and expansion
budgets. The caller sets these independently of the request. Each
receipt records the following deterministic costs for T trials.

| Cost | Accounting |
|---|---|
| `site_draws` | T × n, shared |
| `frame_bits`, `validation_work` | Maximum per-code frame and sparse validation proxies |
| `branch_bits` | Maximum packed search payload over enabled sectors |
| `total_nodes` | T times the sum of per-sector node caps across enabled arms |
| `bp_work` | T times the sum of (n + checks + incidences) × (iterations + 1) across all four sectors |
| `osd_work` | T times the sum of the smaller of `osd_bits` and checks × (n + 1) per sector |

These upper allowances include trials that converge early. The counters
estimate payload and work, without promising peak memory or wall time.
The default receipt ceiling is 131,072 canonical bytes. The CLI allows
one final newline. The request ceiling is 4,096 bytes. See
[`model.py`](../../../src/qeclang/experiments/memory_pair/model.py) for the
full admission policy.

## Validation against the held-out study

At `0847c73` the generic CLI reproduced all four 5% comparisons of the
[fixed order-63 study](../order_63/branch_results.md), including the
complete paired statistics and error-stream digest. For both refinement
comparisons the first discordance, the 3-by-3 outcome table and every
recorded target sector counter also matched. This is a replay of the
same observations. It contributes no new independent trials.

The input A2 is
[`generalized_bicycle_a2.json`](../../../examples/constructions/generalized_bicycle_a2.json).
For a code comparison supply A2 first and
[`cyclic_126_30_10.json`](../../../examples/constructions/cyclic_126_30_10.json)
second. Use the order-63 request above with both policy fields null
for the original comparison, or copy its `target` settings to `source`
for the refined comparison. For a refinement comparison supply the same
code twice with the original request unchanged.

| Comparison | Canonical bytes | Both recover | Target only fails | Source only fails | Both fail |
|---|---:|---:|---:|---:|---:|
| A2 refinement | 2,649 | 1,788 | 0 | 96 | 116 |
| Distance-ten refinement | 2,665 | 1,783 | 0 | 100 | 117 |
| Codes, original | 2,590 | 1,722 | 66 | 61 | 151 |
| Codes, refined | 2,712 | 1,849 | 35 | 34 | 82 |
| Toric refinement, 256 trials | 2,020 | 251 | 0 | 0 | 5 |

Producing each order-63 receipt took 33–37 seconds and inspecting it
took 33–36 seconds, rounded to the nearest second, in one concurrent
run with Python 3.12.12. These are descriptive elapsed times, including
CLI startup. The toric example checks a separate family with the same
interface. Its zero discordances do not establish equal population
failure probabilities.
