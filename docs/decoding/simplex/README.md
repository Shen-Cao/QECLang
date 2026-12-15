# Simplex–repetition decoding

[Documentation](../../README.md) / [Decoding](../README.md)

This family lets you compare three objectives on the same physical
checks. A lower bound on weight, a lightest correction and a most
probable logical class can answer different questions.

## Find a lightest correction

- [The parity-check gap](gap.md) constructs syndromes where even every
  redundant check leaves a gap in a fractional lower bound.
- [Projection and Walsh transforms](projection.md) solve single-slice
  syndromes and give bounds for general inputs.
- [Open-chain trellis](trellis.md) optimizes mixed slices jointly, with
  state cost exponential in the seed check rank.

## Choose a logical class

The [posterior calculation](posterior.md) sums probabilities over all
errors in a class. For the 29-site example with perfect syndromes and
independent Z flips, [crossing analysis](crossing.md) follows the
winning class as the flip probability varies. The
[full envelope](crossing.md#full-decision-envelope) checks the regions,
ties and endpoints for all 4,096 syndromes.
