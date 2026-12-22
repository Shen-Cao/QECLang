# Reference codes and comparisons

[Documentation](../../README.md) / [Analysis](../README.md)

Equal parameters are a reason to compare presentations. A reusable
distance proof needs a verified relation on the physical coordinates.

## Match a candidate

1. Browse the [reference cases](reference_cases.md) with `qeclang catalog list`.
2. Use [fixed-coordinate lookup](lookup.md) when the qubit labels agree.
   The check generators may differ.
3. If labels are unknown, try a [bounded permutation search](css_permutation.md).
   For scalar cyclic seeds, [affine actions](cyclic_affine.md) search a
   restricted set of symmetries before expansion.
4. Use the resulting maps to [transport an archived interval](../../workflows/archive/distance.md).

An exhausted search leaves the comparison open. Different
[stabilizer support invariants](stabilizer_support.md) can rule out
equivalence even under local unitaries and site permutations. Equal
invariants do not settle the question.

## Compare independent implementations

The optional [qLDPC adapter](qldpc_adapter.md) exchanges positive binary CSS
checks. The [pinned comparison](qldpc_comparison.md) records ordering,
rank and distance checks. For the separate bivariate bicycle collection,
see the [published-code audit](../distance/published_bicycle.md).

For a direct comparison with fresh objects per sector, use the
[isolated 0.5.0 comparison](qldpc_050.md). Its Steane example separates
reported values from locally checked bounds.
