# Pair a code construction with a memory experiment

[Documentation](../README.md) / [Workflows](README.md)

The [example program](../../examples/programs/memory_pair.json) constructs
an order-five cyclic lift, lowers it to ordered CSS checks and compares
two decoders on those checks. Its eight trials exercise the data path.

```sh
mkdir -p output
program=examples/programs/memory_pair.json
qeclang run "$program" > output/memory-run.json
qeclang run "$program" --replay output/memory-run.json
qeclang run "$program" --inspect output/memory-run.json
```

Both [workflow operations](programs.md) take a pair of equal-length CSS
inputs in source, target order. The same node may appear twice. Distinct
inputs may have different ranks, numbers of checks and logical dimensions.
Their physical sites are paired by index.

| Operation | Parameters | Execution guarantee |
|---|---|---|
| `css.memory_pair` | `request` | Run the two native decoder policies and retain a producer-computed measurement. |
| `css.import_memory_pair` | `request`, `receipt` | Verify the supplied measurement by replay before releasing the artifact. |

Each output is a `memory_pair` artifact whose payload is the complete
[standalone receipt](../experiments/memory/receipts.md). An import takes the raw payload.
The request is supplied independently. A receipt for a different seed,
budgeted policy, presentation or input order cannot justify the node.
Import verification remains mandatory with `--no-relation-checks`.

## What an inspector establishes

Program admission checks types, widths, the shape of a supplied receipt
and consistency of its counters. At run inspection, each memory node
regenerates its physical errors and decoder decisions. The reader
compares the full trace digest and independently checks both syndromes
and residual classes. It derives paired statistics from the verified
outcomes, ignoring the producer's reported assurance and historical
spending. An altered receipt with a recomputed digest still has to
pass this replay.

The predicate is `paired_block_recovery` with scope `fixed_sample`.
It identifies the node, artifact, ordered input digests, presentation
fingerprints and receipt. The recovery counts concern the specified
errors. The interval calculation assumes the stated sampling model.
The inspection explicitly leaves population performance unverified.
Distance and dimension predicates keep their own proof obligations.

## Resource accounting

`MemoryExecutionLimits` and `MemoryInspectionLimits` extend the cyclic
policies. Programs with memory nodes automatically receive their extra
allowances. Ordinary workflows retain the earlier ledger format unless
the caller explicitly supplies an extended policy.

The cumulative counters are `memory_trials`, `memory_site_draws`,
`memory_bp_work`, `memory_osd_work`, `memory_total_nodes` and
`memory_validation_work`. They reserve full [request costs](../experiments/memory/receipts.md#resource-limits)
before sampling or verification. Validation charges the sum for both
arms even if they reference one code. Frame bits, branch payload bits,
OSD bits, checks, edges, iterations and canonical receipt bytes have
per-node ceilings. The receipt ceiling governs retention. Its exact
size can be known only after producing a new result. An import can
check it before replay.

Equal artifacts occupy storage once. Every node still consumes its own
experiment allowance and inspection charges one certificate per memory
node. In the small example the reader reserves 80 site draws, 5,280 BP
work units, 1,760 OSD payload bits accumulated over all sector calls,
512 branch nodes and 500 validation units. A reader can lower any cap
independently. For example, the following inspection refuses the run
before the experiment and releases no claims.

```sh
qeclang run "$program" --inspect output/memory-run.json --max-memory-total-nodes 511
```

For [archive](archive/archive.md) publication and retrieval the equivalent
allowance is `--max-reader-memory-total-nodes`. The archive reader
inspects again under its own limits. For a local SQLite example use

```sh
qeclang archive put output/memory.sqlite "$program" output/memory-run.json \
  --max-reader-memory-total-nodes 512 > output/memory-bundle.json
key=$(python -c 'import json; print(json.load(open("output/memory-bundle.json"))["bundle_id"])')
qeclang archive get output/memory.sqlite "$key" --max-reader-memory-trials 8
```

## Combine a distance proof and a saved measurement

For the [order-63 code](../experiments/order_63/optimum.md), produce a physical
distance proof and the measurement separately. Use one code as both
inputs so the paired effect measures the decoder change.

```sh
code=examples/constructions/cyclic_126_30_10.json
request=examples/memory_pairs/order63_refinement.json
qeclang cyclic-portfolio run "$code" > output/portfolio.json
qeclang memory-pair run "$code" "$code" "$request" > output/measurement.json
```

Append a verified import to the retained proof program. The proof for
this construction has a `physical` node representing its CSS expansion.

```python
from pathlib import Path
from qeclang.workflow import Program
from qeclang.workflow.json_input import canonical_json, load_json

graph = load_json("output/portfolio.json")["program"]
request = load_json("examples/memory_pairs/order63_refinement.json")
receipt = load_json("output/measurement.json")
graph["nodes"].append({
    "id": "memory", "op": "css.import_memory_pair",
    "inputs": ["physical", "physical"],
    "params": {"request": request, "receipt": receipt},
})
graph["outputs"].append("memory")
program = Program.from_dict(graph)
Path("output/combined.json").write_text(canonical_json(program.to_dict()) + "\n", encoding="ascii")
```

The physical exclusion uses 1,306,232 verification steps. Increase that
allowance on execution and inspection.

```sh
qeclang run output/combined.json --no-relation-checks --max-exclusion-verify-steps 2000000 \
  > output/combined-run.json
qeclang run output/combined.json --inspect output/combined-run.json \
  --max-exclusion-verify-steps 2000000
```

The checked distance claim at `excluded` has n = 126, k = 30 and
distance ten. Its `physical_source` equals both physical fingerprints
in the `memory` claim. The latter reports 1,783 joint successes,
100 recoveries gained by refinement, zero losses and 117 joint failures
on the [same 2,000-trial stream](../experiments/order_63/branch_results.md).
The physical claim consumes the expanded checks, so the cyclic proof
requires the ordered expansion check even with optional checks disabled.
