# Constructing sparse cyclic lifts with a dimension floor

[Documentation](../../README.md) / [Constructions](../README.md) / [Divisor domains](README.md)

A [domain specification](../../../examples/domains/a2_divisor.json) fixes a cyclic order, two support sizes, a common polynomial divisor and an anchor convention. It describes a finite set of ordered seed pairs. Every member has at least twice the divisor degree in logical qubits. An individual member can have more. The domain can also be empty.

To rule out a distance target before indexing any support pairs, try the [domain ceiling](distance.md).
To prove that a particular member attains the maximum distance, use the [optimality checker](optimum.md).
If the requirement is a minimum rate with no specific divisor, start with a [dimension census](../rates/census.md).

## Reproduce an indexed construction

```sh
mkdir -p output
spec=examples/domains/a2_divisor.json
source_file=examples/constructions/generalized_bicycle_a2.json
qeclang cyclic-domain count "$spec" > output/count.json
qeclang cyclic-domain check "$spec" output/count.json
qeclang cyclic-domain rank "$spec" "$source_file" > output/ranked.json
qeclang cyclic-domain check "$spec" output/ranked.json
qeclang cyclic-domain select "$spec" 34 --format construction > output/selected.json
qeclang cyclic-portfolio run output/selected.json > output/selected-proof.json
qeclang cyclic-portfolio inspect output/selected.json output/selected-proof.json
```

The count is 900. Index 34 gives the exact ordered A2 construction, with 126 physical and 28 logical qubits. Its distance of eight requires the separate [portfolio calculation](../cyclic/distance/portfolio.md). To draw an index uniformly, use `qeclang cyclic-domain sample "$spec" --seed 17`. The receipt certifies the selected index and its lift. It makes no claim about the history of the random draw.

## Domain convention

| Field | Meaning |
|---|---|
| `schema` | `qeclang.cyclic_divisor_spec.v1` |
| `order` | Positive cyclic order L |
| `divisor` | Canonical lowercase hexadecimal GF(2) polynomial D dividing x^L + 1. Bit j is the coefficient of x^j. |
| `weight_a`, `weight_b` | Number of distinct nonzero monomials in each seed, from zero to L independently |
| `anchored` | Require exponent zero in each nonempty support when true |

For physical seed exponents A and B, order the **syndrome supports** S = −A modulo L and T = B. Each set is a sorted tuple of least nonnegative residues. Both corresponding polynomials must be divisible by D. Pair ordering is lexicographic in (S,T), with the second coordinate changing fastest. Indices start at zero. For A2 the S and T positions are 1 and 4, so the pair index is 1 × 30 + 4.

The divisor `0x1` imposes no restriction. The zero polynomial has empty support and is divisible by every allowed D. For D of degree r, any admitted pair has k ≥ 2r and rate at least r/L. In both sectors the check weight is `weight_a + weight_b`, which is also the total number of incident checks per qubit. These facts follow from the [dimension and indexing argument](../../../report/sections/cyclic_quotient/divisors.tex).

Anchoring removes some translation redundancy. A positive-weight support with w sites has w possible choices of origin before accounting for periods. The anchored population is w/L times the unanchored population. A domain index names a presentation, and distinct indices can still describe equivalent codes. A general unit multiplier of the cyclic group may change the chosen divisor.

## Python

```python
from qeclang.constructions.cyclic_domain import (
    CyclicDivisorSpec, build_cyclic_domain, certify_cyclic_choice, check_cyclic_choice,
)

spec = CyclicDivisorSpec(63, 0x7c39, 5, 5)
domain = build_cyclic_domain(spec)
assert (domain.count_a, domain.count_b, domain.size) == (30, 30, 900)
lift = domain.select(34)
assert domain.rank(lift) == 34
proof = certify_cyclic_choice(domain, 34)
checked = check_cyclic_choice(spec, proof)
assert checked["status"] == "checked"
assert checked["k"] == checked["dimension_floor"] == 28
```

The immutable index can serve multiple selections. Equal weights share a table. `domain.summary()` and `check_cyclic_count` support an independent population check without selecting a member or solving for the exact dimension. A choice receipt contains the canonical construction, pair index and [quotient chart](../cyclic/coordinates.md). Its chart can be passed directly to the [workflow builder](../cyclic/workflows.md) through the Python API.

## Costs and limits

For each seed, remove a forced anchor if present. Split the remaining sorted positions into a prefix of size h and a suffix of size t, as evenly as possible with h ≤ t. Index suffixes by polynomial residue. For each prefix, a binary search within its required bucket selects exactly the suffixes beginning after the last prefix site. Store block lengths cumulatively for random access. The independent verifier sweeps the first suffix site, maintaining histograms of available prefixes and of prefixes earlier than a submitted one.

`DivisorLimits` defaults to order at most 4,096, 128 terms per seed, 500,000 half tuples per weight and 10,000,000 operation groups each for indexing and chart work. The CLI accepts `--max-order`, `--max-terms`, `--max-half-tuples`, `--max-steps`, `--max-chart-steps` and `--max-input-bytes`. The half-tuple cap applies before enumeration. The step counter includes residue preparation and tuple-size charges. It excludes hashing, bit complexity, Python container overhead and the cost of individual index queries. Choice production reports index preparation and chart production separately. Readers have their own ceilings.

The half tables can still grow combinatorially. A budget refusal establishes no count or distance. A verified count of zero proves infeasibility within the declared domain. A dimension floor alone can coexist with very small distance. See [validation and repeated factors](validation.md).
