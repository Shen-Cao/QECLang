# Logical interfaces

[Documentation](../../README.md) / [Experiments](../README.md)

A memory experiment can begin in a known state. An encoder has a
stronger obligation. It must also preserve the relative phases of
unknown logical amplitudes.

| Question | Experiment |
| --- | --- |
| Does a physical Clifford circuit implement the specified signed logical action? | [Steane encoder and logical ports](ports.md) checks one and two blocks and a separate feedback clock. |
| What survives a joint parity measurement? | [Two Steane blocks](measurement.md) covers exact branch probabilities, logical signs and conditional correction. |
| Can a joint X measurement preserve three logical ports? | [Two four-site blocks](four_site_measurement.md) checks the complete conditional Pauli correlations. |
| Can one logical T meet a deadline? | [Magic state supply](magic_supply.md) verifies the ideal action and accounts for retries, storage and feedback. |

The [memory comparisons](../memory/README.md) use a different preparation
boundary. Their costs do not include this encoder.

The [evidence runtime map](evidence_runtime.md) explains what the four
readers share. Keep candidate pins separately and discard any partial
output from a failed command.
