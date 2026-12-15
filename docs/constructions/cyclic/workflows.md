# Composing symbolic cyclic proofs

[Documentation](../../README.md) / [Constructions](../README.md) / [Cyclic quotients](README.md)

One program can combine a logical upper witness with a low-weight exclusion, verify a logical-orbit calculation, and carry the resulting bounds to a direct sum. Neither execution nor independent inspection needs expanded matrices. The program includes its proof inputs, so another reader can check the result without the original producer files.

## Check an exact distance and reuse it

Start with a 30-qubit [scalar lift](../../../examples/constructions/shift_orbits_15.json). The matrix caps below prohibit physical expansion.

```sh
mkdir -p output
child=examples/constructions/shift_orbits_15.json
parent=examples/constructions/four_shifted_copies.json
qeclang cyclic-quotient certify "$child" > output/chart.json
qeclang cyclic-quotient low-weight "$child" output/chart.json > output/low.json
qeclang cyclic-quotient distance "$child" output/chart.json > output/orbits.json
qeclang cyclic-quotient program "$child" output/chart.json output/low.json output/orbits.json > output/proof.json
qeclang run output/proof.json --max-axis 0 --max-matrix-bits 0 > output/proof-run.json
qeclang run output/proof.json --max-axis 0 --max-matrix-bits 0 --inspect output/proof-run.json
qeclang run output/proof.json --max-axis 0 --max-matrix-bits 0 --replay output/proof-run.json
```

The builder names the chart-only interval `baseline`, imports proof number `i` as `proof_i` and intersects it with the current result at `join_i`. The output here is `join_1`. The low-weight calculation already proves distance three. Both imports must pass verification even when the two resulting intervals share a digest.

Publish the program and run explicitly. The following commands recover just the proof dependencies of `join_0` and bind them to the normalized component of a four-copy construction. The new program omits the orbit calculation.

```sh
qeclang archive put output/proofs.sqlite output/proof.json output/proof-run.json > output/entry.json
key=$(python -c 'import json; print(json.load(open("output/entry.json"))["bundle_id"])')
qeclang cyclic-components factor "$parent" > output/factor.json
qeclang archive reuse-cyclic output/proofs.sqlite "$key" join_0 "$parent" output/factor.json > output/reused.json
qeclang run output/reused.json --max-axis 0 --max-matrix-bits 0 --max-cyclic-transitions 0 > output/reused-run.json
qeclang run output/reused.json --max-axis 0 --max-matrix-bits 0 --max-cyclic-transitions 0 --inspect output/reused-run.json
```

The last claim has `n=120`, `k=16`, and `distance=3`. Retrieval verifies the entire original bundle, including its orbit calculation. Only the resulting program can skip that work. An existing archive need not be modified to derive a new program. If the standalone evidence is already available, the direct equivalent is

```sh
qeclang cyclic-quotient program "$parent" output/chart.json output/low.json --factor output/factor.json
```

The corresponding Python interfaces are `qeclang.workflow.cyclic.builder.cyclic_program` (returns a JSON-compatible dictionary) and `qeclang.archive.make_cyclic_reuse_program` (returns a parsed `Program`). Both accept a bare component certificate. The builder accepts a bare chart and complete standalone proof receipts. The CLI also unwraps the matching successful chart and factor production results.

## Types and proof rules

`cyclic_chart` holds the checked [polynomial chart](coordinates.md). A `cyclic_distance_claim` identifies a finite scalar lift by its construction fingerprint and reports both ranks, the physical and logical dimensions, its status, the interval and the exact value when available. It concerns full Pauli distance. The sector isometry exchanges the two blocks and inverts cyclic indices. Physical CSS generator records have different source identities.

| Operation | Premises and conclusion |
|---|---|
| `lift.cyclic_elementary` | A monomial seed gives full check ranks. Two empty seeds give free qubits. This proof uses no polynomial chart. |
| `lift.import_cyclic_chart` | Verify the source and both sets of polynomial identities. The resulting dimension claim is useful even if a later proof fails. |
| `lift.cyclic_chart_distance` | Derive the upper bound from the canonical Z class `(0,1)` and the lower bound one when logicals exist. |
| `lift.import_cyclic_low_weight` | Reconstruct the completed physical exclusions and check any nonzero class supplied as a witness. |
| `lift.import_cyclic_logical` | Check both physical syndromes, odd overlap and the requested class. Use the lighter of the logical and its anticommuting partner. A zero class is ineligible. |
| `lift.import_cyclic_distance` | Verify the [orbit coverage](distance/code_distance.md), class minima or intervals and attainable upper. Uncovered classes retain their own conservative lower bound. |
| `lift.cyclic_from_binomial` | Convert an already verified scalar cyclic period-lattice certificate to an exact interval. This path requires no polynomial chart. |
| `lift.cyclic_intersection` | For two verified claims on the same lift, use the larger lower bound and smaller upper bound. Reject inconsistent dimensions or disjoint intervals. |
| `lift.cyclic_transport` | Require the child to be the direct output of `lift.cyclic_component` on the supplied parent. Multiply each rank and the logical dimension by the checked multiplicity. Keep both distance endpoints unchanged. |
| `lift.cyclic_exclusion` | Raise the finite lower endpoint with an imported physical exclusion in one sector. |
| `lift.cyclic_from_css` | Intersect with a sector or full distance claim on the verified physical expansion. |

Both physical operations require a direct `lift.css` edge from the same nominal lift. Using the edge in either operation makes the complete row comparison mandatory, even under `--no-relation-checks`. The [automatic portfolio](distance/portfolio.md) can select these operations when the symbolic interval stays open. Archive reuse can recover one such expansion together with imported physical witnesses, exclusions and their distance joins. The new program repeats the expansion under its own matrix limits.

A code with zero logical qubits has status `no_logicals` and no finite endpoints, including after transport. Factorization alone cannot establish a distance. Imported lower bounds must apply to all logical classes. A minimum in one specified class can supply an upper witness via `cyclic-quotient materialize`.

The proof graph binds inputs by nominal node identifier. Every compact proof omits its standalone `chart_certificate` and takes a checked chart node instead. Inspection records both `premise_nodes` and premise artifact digests. Artifact deduplication never substitutes for checking an operation. A cyclic claim payload in isolation supplies no evidence for its asserted endpoints.

## Resource limits and refusals

Execution and inspection automatically extend the ordinary workflow budgets when a graph includes these symbolic claims. Python callers can set explicit `CyclicExecutionLimits` and `CyclicInspectionLimits`. Existing CSS-only study configurations keep their original counter fields.

| Run flag | Charged work |
|---|---|
| `--max-cyclic-algebra-steps` | Polynomial chart and proof arithmetic, including rechecking the shared chart at each import |
| `--max-cyclic-transitions`, `--max-cyclic-state-visits` | Backward trellis work over all imported orbit proofs |
| `--max-cyclic-orbit-steps` | Shift applications to verify first-return periods |
| `--max-exclusion-verify-steps` | Structural low-weight checks, shared with other exclusion verification |
| `--max-lift-comparison-units` | Checked factorization and binomial certificate work, shared with other lift comparisons |

`--max-lift-degree` caps the order of the **analyzed** cyclic lift, which may be much smaller than the parent. The program and artifact admission bounds still apply to both. The per-receipt orbit reader retains its default span, workspace, orbit count and byte ceilings. These work counters exclude JSON processing, hashing, Python object overhead and elapsed time. The archive accepts the four additional cumulative counters as `--max-reader-cyclic-…` options.

A verified bounded receipt is a successful proof input. If a reader cannot check the entire imported result, the import stops. Earlier complete nodes can be inspected with `--allow-prefix` when the producer saved the refusal. A reader that exhausts its own limits while inspecting a completed run releases no workflow claims. A lower-cost workflow can preserve independently checked earlier facts by omitting expensive later inputs. Strict replay additionally depends on the producing runtime and execution policy.

Archive reuse accepts an exact normalized child match and one selected completed proof graph. Select the pre-transport child node for reuse. It does not search for affine equivalences or reconstruct nested transports. Neither the direct-sum identity nor the interval join transfers decoding performance or fault-tolerance guarantees.

[Validation on published codes, orbit evidence and zero-dimensional codes](workflow_validation.md)
