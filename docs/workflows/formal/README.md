# Lean verification

[Documentation](../../README.md) / [Workflows](../README.md)

The [Lean project](../../../formal/README.md) contains the pinned toolchain,
build commands and fixtures. Each guide below states what the checker
establishes and how to replay a bounded example.

| Evidence | Checked statement |
| --- | --- |
| [Binary rank](rank.md) | A factorization and two one-sided inverses establish the exact row rank of the supplied matrix. |
| [Parity witness](parity.md) | A CSS operator has zero syndrome and an odd pairing that rules out stabilizer membership. |
| [Half-support exclusion](exclusion.md) | A finite support-splitting criterion rules out low-weight logicals. |
| [Coverage cuts](coverage.md) | An integer bound justifies pruning a particular decoder node or child. |
| [Minimum correction](../../decoding/minimum/correction.md) | The given binary correction satisfies the syndrome and attains a global lower bound. |
| [Redundant checks](../../decoding/minimum/redundant.md) | Explicit XOR equations transfer a minimum proof to the original system. |

Theorems apply to the data admitted in Lean. The Python readers and
translation into literals are separate from those proofs. For inspection
of saved workflow artifacts, see the [Python reader](../execution.md).
