# Scalar cyclic quotients

[Documentation](../../README.md) / [Constructions](../README.md)

For a lift over one cyclic group, work with binary polynomials modulo
`x^L + 1`. A quotient chart labels logical classes without enumerating
all physical stabilizer translates.

| Step | Method | Independent checks and examples |
| --- | --- | --- |
| Label a closed word or construct a representative | [Logical coordinates](coordinates.md) | [Physical rows and repeated roots](validation.md) |
| Detect repeated components and analyze one copy | [Direct-sum reduction](direct_sum.md) | [Checks on the 120-site example](component_validation.md) |
| Bound the distance or minimize one class | [Cyclic distance methods](distance/README.md) | [Six published constructions](distance/portfolio_validation.md) |
| Combine proofs and transport them to the parent | [Cyclic workflow and reuse](workflows.md) | [Measured proof composition](workflow_validation.md) |

For exactly two terms in each seed, a [binomial certificate](../binomial/distance.md)
gives a separate route to exact distance. To compare two seed descriptions
under translations and group automorphisms, see [affine actions](../../analysis/catalog/cyclic_affine.md).
