# Reproducible experiments

[Documentation](../README.md)

Pick a protocol before looking at the outcomes. Each study specifies
its population, inputs, budgets and comparison rules.

| Goal | Guide |
| --- | --- |
| Generate and rank candidates under a budget | [Structured search and study audits](search/README.md) |
| Compare decoder policies or simulate extraction faults | [Memory experiments](memory/README.md) |
| Verify an encoder, signed Clifford maps, joint measurement branches and [one logical T](logical/magic_supply.md) | [Logical interfaces](logical/README.md) |
| Check three surviving logical qubits and their correlations | [Four-site blocks and joint X](logical/four_site_measurement.md) |
| Rebuild a finite optimum and compare two 126-qubit codes | [Order-63 case study](order_63/README.md) |

For a quick first run, use the [seeded examples](../start/examples.md).
The [results guide](../project/results.md) collects findings across
studies. See [benchmark design](../project/roadmap.md#benchmark-design)
for controls to include in a new comparison.

Keep generated records in an ignored directory such as `output/`.
Campaign scripts may require a new directory. A resumed study instead
expects the same configuration and runtime as the saved database.
