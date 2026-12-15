# Structured code constructions

[Documentation](../README.md)

A construction manifest retains seeds, group orders and site ordering.
Keeping that structure available can avoid expanding matrices or
enumerating physical errors. Start with [construction records and families](families.md)
for the input formats, locality bounds and rank methods.

## Choose by input

| Given | Use | What it can establish |
| --- | --- | --- |
| Two binary check matrices | [Hypergraph product example](../start/examples.md#build-a-hypergraph-product-in-python) | Physical checks, homology and bounded distance |
| Two terms in each scalar seed over a finite abelian group | [Binomial codes](binomial/README.md) | Exact distances, shortest physical logicals and residual classes |
| Arbitrary scalar seed supports over one cyclic group | [Cyclic quotients](cyclic/README.md) | Logical coordinates, component reductions and distance intervals |
| A required common divisor and fixed seed weights | [Divisor domains](domains/README.md) | Indexed candidates, distance ceilings and finite optima |
| A logical dimension floor at fixed order and weights | [Dimension census](rates/README.md) | Minimal divisor domains covering all eligible pairs and a screen for distance targets |

To compare candidates as they are generated, see [search experiments](../experiments/search/README.md).
For saved rank traces and checked expansion, see [lifted-product workflows](../workflows/lifted.md).
