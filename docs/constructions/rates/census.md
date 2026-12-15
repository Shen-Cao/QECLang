# Counting sparse cyclic lifts by logical dimension

[Documentation](../../README.md) / [Constructions](../README.md) / [Rate constraints](README.md)

A [fixed divisor](../domains/indexing.md) guarantees a dimension floor but can miss other codes of the same rate. A rate specification instead fixes the cyclic order L, the two seed weights and a minimum logical dimension. The census returns the complete distribution of k, the eligible population and a list of divisor domains covering it.

## Reproduce the order-24 example

```sh
mkdir -p output
spec=examples/rates/order_24.json
qeclang cyclic-rate census "$spec" > output/rate.json
qeclang cyclic-rate inspect "$spec" output/rate.json
qeclang cyclic-rate domain "$spec" output/rate.json 0 > output/domain.json
qeclang cyclic-domain count output/domain.json
```

The [example](../../../examples/rates/order_24.json) requests four terms in each seed and at least six logical qubits. Its two minimal divisors are `0x9` and `0xf`. Domain zero contains the published A3 construction. The export uses anchored supports unless given `--unanchored`. Every export checks the census before selecting the divisor. The index is the zero-based position in `domains`, which is sorted by the divisor's integer coefficient mask.

The [order-63 specification](../../../examples/rates/order_63.json) sets both weights to five and `min_k` to 28. The [measured census](validation.md) finds 38 minimal divisor domains. They overlap. Adding their individual counts would overstate the eligible population.
The [rate screen](screen.md) can group these domains by verified coordinate changes before applying a distance target.

## What is counted?

For the native supports A and B, the two Z syndrome patterns are S = −A modulo L and T = B. Let f be the polynomial x^L + 1. Each single support is grouped by its exact gcd with f. To combine groups p and q, multiply their multiplicities and credit the product to the exact common gcd of p and q. That exact polynomial g determines the logical dimension k = 2 deg(g). The rate is k/(2L). All dimensions are even, so an odd `min_k` has the same effect as rounding it upward to the next even number.

The anchor condition requires exponent zero in each nonempty support. Translation preserves the exact gcd. For a positive weight w and a fixed gcd, the anchored count is w/L of the total. The zero support contributes once under either convention. All populations are counts of ordered presentations, including equivalent ones.

| Field | Interpretation |
|---|---|
| `seed_a`, `seed_b` | Exact single-support gcds with counts under both anchor conventions |
| `classes` | Disjoint classes by exact common gcd, including k below the threshold |
| `histogram` | Disjoint dimension bins across the complete family |
| `anchored_pairs`, `total_pairs` | Counts before applying the threshold |
| `eligible_anchored_pairs`, `eligible_pairs` | Counts of the union satisfying k ≥ min_k |
| `domains` | Divisibility-minimal **realized** eligible gcds with counts of all their multiples |

Every eligible pair belongs to at least one exported domain. A pair whose gcd is divisible by several minimal divisors appears in each of those domains. The exact classes supply the nonduplicated total. A certified population of zero is distinct from a refused census. The census supplies no distance claim.

## Verification and limits

```python
from qeclang.constructions.cyclic_rate import (
    CyclicRateSpec, certify_cyclic_rate, check_cyclic_rate,
)

spec = CyclicRateSpec(63, 5, 5, min_k=28)
record = certify_cyclic_rate(spec)
review = check_cyclic_rate(spec, record)
assert review["status"] == "checked"
assert review["eligible_anchored_pairs"] == 788_000
```

The producer packs the remainders of each monomial modulo the relevant irreducible powers. A guard bit above each remainder permits a single simultaneous zero test. This retains repeated factors at even orders. Equal support weights share one enumeration. Independent inspection traverses supports as fixed-popcount masks and computes gcds directly by leading-term cancellation. It checks the pair totals against the direct binomial counts. [Mathematical derivation](../../../report/sections/cyclic_quotient/rate.tex).

`RateLimits` defaults to `max_order=512`, `max_terms=128` per seed, `max_supports=1_000_000` over the distinct weights, `max_groups=4096` per histogram, `max_products=1_000_000` ordered group combinations, `max_bits=128_000_000` for workspace estimates and `max_steps=100_000_000`. CLI options replace underscores with hyphens. The producer reserves packed table and factorization space. The reader has a separate histogram workspace estimate. Neither policy measures Python container overhead. Both return `budget_exhausted` without partial population claims if they cannot complete.

The single-support count still grows combinatorially with weight. This approach is useful when the full pair population is prohibitive but each anchored single-support list can be traversed once.
