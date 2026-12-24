# Logical interfaces

[Documentation](../../README.md) / [Experiments](../README.md)

A memory experiment can begin in a known state. An encoder has a
stronger obligation. It must also preserve the relative phases of
unknown logical amplitudes.

| Question | Experiment |
| --- | --- |
| Does a physical Clifford circuit implement the specified signed logical action? | [Steane encoder and logical ports](ports.md) checks one and two blocks and a separate feedback clock. |
| What survives a joint parity measurement? | [Two Steane blocks](measurement.md) covers exact branch probabilities, logical signs and conditional correction. |

The [memory comparisons](../memory/README.md) use a different preparation
boundary. Their costs do not include this encoder.
