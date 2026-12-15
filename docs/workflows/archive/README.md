# Archiving and reusing evidence

[Documentation](../../README.md) / [Workflows](../README.md)

[Publish and retrieve a bundle](archive.md) to store a program and a run
under a digest. The archive supports in-memory and SQLite stores. A
reader verifies the supplied evidence again under its own policy.

## Choose what should transfer

| Source evidence | Reuse guide | What the target receives |
| --- | --- | --- |
| Logical operator and separating dual | [Rebind a witness](witness.md) | An upper bound after verifying a change of generators |
| Checked lower and upper premises | [Reconstruct a distance interval](distance.md) | A sector or full-distance interval on a verified equivalent presentation |
| Symbolic evidence on a common component | [Reuse a cyclic proof](../../constructions/cyclic/workflows.md) | A checked distance conclusion for the new parent |

A change of generators can alter decoder messages and circuit behavior.
For a recovery comparison on new checks, run a [memory experiment](../memory.md).
