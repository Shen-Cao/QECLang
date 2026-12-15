# Binomial codes

[Documentation](../../README.md) / [Constructions](../README.md)

Each scalar seed has exactly two nonzero terms. The two translations
define a lattice of periods. A shortest period determines the distance,
and its physical realization depends on the component and CSS sector.

| Task | One cyclic factor | Product of cyclic factors |
| --- | --- | --- |
| Compute dimension and distance | [Period lattice](distance.md) | [Component counts and rectangular tori](abelian.md) |
| Construct a physical logical and its conjugate | [Cyclic paths](logicals.md) | [Product-group paths](product_logicals.md) |

## Classify a decoder residual

Start with a [single error and correction](residuals.md). A nonzero
syndrome identifies violated checks. For a closed residual, the winding
class on each component determines logical success.

For repeated trials, [prepare the geometry once](residual_batches.md).
The [matched measurements](prepared_residuals.md) compare the work and
receipt size with separate one-shot classifications.
