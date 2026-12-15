# Symbolic distance bounds through weight three

[Documentation](../../../README.md) / [Constructions](../../README.md) / [Cyclic quotients](../README.md) / [Distance](README.md)

The 126-qubit A2 example has 28 logical qubits. Its [orbit calculation](orbit_distance.md) covered 252 of the 268,435,455 nonzero Z classes under the recorded limits. Checking low-weight syndrome columns directly from the cyclic seeds gives a lower bound of four without visiting any logical-class orbits or constructing binary matrices. The [polynomial chart](../coordinates.md) also supplies a weight-20 logical, yielding the interval `[4,20]`.

## Produce and inspect a bound

```sh
mkdir -p output
source_file=examples/constructions/generalized_bicycle_a2.json
qeclang cyclic-quotient certify "$source_file" --format certificate > output/a2-chart.json
qeclang cyclic-quotient low-weight "$source_file" output/a2-chart.json \
  --through 3 > output/a2-bounds.json || test "$?" -eq 2
qeclang cyclic-quotient inspect-low-weight "$source_file" output/a2-bounds.json
```

The chart input accepts either a bare certificate or the complete successful `certify` result. The inspector needs only the original construction and the saved low-weight result, which contains the chart. Inspect the `status` field when the producer returns exit code 2. It can indicate a valid open interval (`bounded`) or a refusal. An `exact` result or a code with `no_logicals` returns zero. The inspector returns zero for `checked`, including a verified interval whose endpoints differ.

Use `--through 1`, `2` or `3` (default) to set the largest weight to examine. The field `excluded_through` records the highest weight through which all nontrivial logicals have been ruled out. The lower bound for a code with logical qubits is one greater. A light logical can close the interval even before all requested layers have been examined. With zero logical qubits the distance and both endpoints are null.

## Reading the evidence

The calculation works in the Z sector. Swapping the physical blocks and reversing cyclic site indices exchanges the two sectors and preserves weight. The resulting bounds therefore hold for full Pauli distance. The [derivation](../../../../report/sections/cyclic_quotient/low_weight.tex) explains how translations reduce the number of membership checks.

* A weight-one word is closed exactly when its syndrome column vanishes.
* A pair is closed when the two columns agree. The pair can still be a stabilizer. The proof uses cyclic periods and translations to reduce the necessary checks.
* In a closed triple of nonempty columns, two columns come from the same block. The remaining column must overlap each of these two on exactly half its own entries. The symmetric difference of either overlapping pair must equal the third column. If both seeds have odd cardinality, parity alone rules out closed triples.

For A2 the two Z-error syndrome patterns have supports `{0,1,14,16,22}` and `{0,3,13,20,42}` modulo 63. Each pattern has five sites, so a nontrivial period would require a common divisor of 5 and 63 greater than one. Only the first contains adjacent sites. Thus there are no within-block or cross-block column coincidences. Odd column weight excludes closed singletons and triples.

The lists in `proof.layers` correspond to successive excluded weights. Each entry identifies a closed Z support and a multiplier for reconstructing it from stabilizer generators. An empty list for a weight indicates that no membership checks were needed. The inspector regenerates the required representatives from the original column patterns.

A nonzero class in `proof.witness` gives a physical upper bound. When the witness is absent and the code has logical qubits, the chart's canonical Z class `(0x0,0x1)` supplies the upper bound. Its weight need not be minimal. For the [order-15 construction](../../../../examples/constructions/shift_orbits_15.json) the weight-three chart witness and the exclusions through weight two already meet at distance three.

## Limits and partial results

The producer and inspector each use their own limits.

| Option | Scope |
|---|---|
| `--max-input-bytes` | Bytes per JSON input |
| `--max-order`, `--max-terms` | Cyclic order and combined seed support size |
| `--max-steps` | Quotient chart admission, reported as `chart_steps` |
| `--max-low-weight-steps` | Structural work including polynomial membership checks, reported as `steps` |
| `--max-obligations` | Cumulative number of low-weight representatives under consideration |

With `--max-low-weight-steps 0` on A2, successful chart admission still gives `[1,20]`. Incomplete layers contribute no exclusion. A reader that runs out of work reports `budget_exhausted`. Only evidence it has independently verified can support its returned bounds.

The polynomial chart uses packed words whose size can grow with the cyclic order. For many identical direct summands, [factor the construction](../direct_sum.md) before assessing a component. The low-weight receipt identifies the construction actually supplied.

[Physical validation](low_weight_validation.md) covers every support pair through cyclic order six, six published constructions and independent refusal controls.
