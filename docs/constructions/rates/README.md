# Dimension and rate constraints

[Documentation](../../README.md) / [Constructions](../README.md)

At fixed length, a minimum rate imposes a minimum logical dimension.
For fixed seed weights, `qeclang cyclic-rate` analyzes the possible
dimensions before any individual distance search.

1. [Count by dimension](census.md) and construct divisor domains that
   cover the eligible pairs. The domains can overlap.
2. [Check the spectrum](validation.md) against the small controls and
   the order-63 calculation. Both anchored and unrestricted counts
   refer to ordered seed pairs.
3. [Screen distance targets](screen.md) using verified domain bijections
   and logical words shared by a whole domain.

A screen can leave a target open. The [order-63 study](../../experiments/order_63/README.md)
combines domain bounds, affine covers and one attaining code to settle
the finite maximum.
