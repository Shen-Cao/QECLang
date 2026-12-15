# Finite channels and recovery

[Documentation](../../README.md) / [Foundations](../README.md)

Use this path for small systems where the full input and output spaces
fit in memory. The matrices grow exponentially with the number of qubits.
The examples use numerical tolerances and report any requested repairs.

1. [Define a channel](maps.md) using Kraus operators or an input-major
   Choi matrix. Check dimensions and trace preservation before composing maps.
2. [Prepare the encoding](encoding.md). A subsystem isometry requires an
   explicit gauge state to determine a channel on the logical input.
3. [Optimize recovery](recovery.md) for that fixed encoder and a maximally
   mixed logical input. Read the primal and dual diagnostics before using
   the resulting channel.

Use the `numeric` extra for dense checks and `sdp` for optimization.
The [amplitude-damping example](../../start/examples.md#optimize-recovery-under-amplitude-damping)
shows how to run the solver. For syndrome-based recovery on physical
checks see [decoding](../../decoding/README.md).
