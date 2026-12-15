# Minimum binary corrections

[Documentation](../../README.md) / [Decoding](../README.md)

For a binary check matrix `H` and syndrome `s`, a minimum proof needs
a word `e` with `H e = s` and a lower bound equal to its Hamming weight.
This concerns a single binary system. It leaves logical success open.

1. [Check a candidate](correction.md) using integer prices and optional
   parity constraints. The guide includes Python and Lean verification.
2. [Add redundant equations](redundant.md) when the original price bound
   is too weak. The checker verifies how each new row follows from the
   original ones.
3. [Compare pairs and triples](price_separation.md) on examples where
   every pair fails the price criterion but selected triples succeed.

The [simplex–repetition construction](../simplex/gap.md) shows why even
all redundant checks can leave a gap. For a search that produces candidate
corrections see [syndrome branching](../branch.md).
