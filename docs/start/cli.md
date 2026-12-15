# Command-line reference

[Documentation](../README.md) / [Getting started](README.md)

[Install QECLang](README.md#install-the-core) to use `qeclang`.
The same interface is available as `python -m qeclang`. For available flags and subcommands,
request help at any level.

```sh
qeclang --help
qeclang distance --help
qeclang cyclic-quotient minimize --help
```

All commands below follow `qeclang`. A code JSON file contains physical
checks. A construction manifest contains seeds and ordering data. A workflow
program describes operations on those inputs. Keep each file with the
command that produced it.

## Physical codes

| Command | Use it to |
| --- | --- |
| [`inspect`, `export`](examples.md#export-a-code-and-read-it-back) | Read parameters or save a named code as JSON. |
| [`distance`](examples.md#compare-distance-methods) | Bound the minimum logical weight. Read the status and both bounds for each sector. |
| [`region`, `assess`](../foundations/api.md#regions-and-assessed-bounds) | Look for a logical on selected sites or assemble checked ranks and distance evidence. |
| [`catalog`](../analysis/catalog/README.md) | List references, check equality, search for permutations or audit published bicycle codes. |
| [`stabilizer-support`](../analysis/catalog/stabilizer_support.md) | Compare minimum stabilizer supports and overlaps. |

## Structured constructions

| Command | Use it to |
| --- | --- |
| [`construction`, `family`](../constructions/families.md) | Analyze a finite manifest or select a lift of a family. |
| [`binomial-distance`, `binomial-logical`, `binomial-residual`](../constructions/binomial/README.md) | Solve the two-binomial case, construct physical witnesses or classify residuals. |
| [`cyclic-quotient`, `cyclic-components`](../constructions/cyclic/README.md) | Compute logical coordinates and class minima, or factor repeated summands. |
| [`cyclic-portfolio`](../constructions/cyclic/distance/portfolio.md) | Combine symbolic and physical proofs under a shared budget. |
| [`orbit`](../analysis/catalog/cyclic_affine.md) | Compare seed pairs under cyclic affine actions. |
| [`cyclic-domain`](../constructions/domains/README.md) | Index, bound or optimize pairs with a prescribed divisor. |
| [`cyclic-rate`](../constructions/rates/README.md) | Count dimensions at fixed seed weights and screen rate constraints. |

## Programs and searches

| Command | Use it to |
| --- | --- |
| [`run`](../workflows/README.md) | Execute a program, reproduce its run or check saved claims. |
| [`archive`](../workflows/archive/README.md) | Publish to a chosen store, retrieve a bundle or reuse evidence. |
| [`search`](examples.md#sample-candidates-and-audit-a-separate-study) | Sample bicycle candidates and emit one JSON record per trial. |
| [`study`, `study-results`, `study-audit`](../experiments/search/studies.md) | Resume a cyclic study, read its results or reassess a trial. |
| [`checked-study`, `feedback-study`](../experiments/search/checked.md) | Select parents using verified scores or refine ties during mutation. |
| [`portfolio-study`](../experiments/search/portfolio_selection.md) | Rank cyclic proposals by checked intervals and locality. |

## Corrections and memory experiments

| Command | Use it to |
| --- | --- |
| [`simulate`](examples.md#estimate-memory-failure-rates) | Estimate failure rates with perfect syndromes. |
| [`decode-syndrome`](../decoding/branch.md) | Search for a correction of a supplied binary syndrome. |
| [`minimum-correction`](../decoding/minimum/README.md) | Certify the minimum weight of a correction. |
| [`simplex-gap`](../decoding/simplex/README.md) | Compare minimum weights, logical posteriors and decisions over a noise interval. |
| [`decode-pair`, `decode-matched`, `memory-pair`](../experiments/memory/README.md) | Compare recoveries on shared errors or replay a saved measurement. |
| [`circuit-memory`](../experiments/memory/circuits.md) | Simulate sequential extraction with explicit faults using Stim. |
