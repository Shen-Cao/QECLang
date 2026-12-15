# Distance methods and exclusions

[Documentation](../../README.md) / [Analysis](../README.md)

A nontrivial logical of weight `w` gives an upper bound. Excluding all
nontrivial logicals through weight `t` gives a lower bound of `t + 1`.
Apply both statements to the same code and sector. For CSS codes with
logical qubits, the full distance is the smaller sector distance.

## Choose a method

| Goal | Method |
| --- | --- |
| Get an interval under a fixed budget | [Distance portfolio](portfolio.md) combines exhaustive layers with verified upper witnesses. Numerical solver bounds are reported separately. |
| Rule out weights one and two | [Column checks](low_weight.md) test zero and repeated syndrome columns, including stabilizer degeneracy. |
| Extend through weight three | [Syndrome-class triples](low_weight_three.md) supply the extra exclusion used on the 32-site toric code. |
| Exclude higher weights | [Half-support splitting](half_support.md) compares partial supports with a common syndrome. |
| Exploit sparse parity checks | [Syndrome branching](syndrome_branch.md) explores supports from violated checks and verifies the resulting coverage. |

To combine the lower and upper premises, use a [distance workflow](../../workflows/distance.md).
For a worked comparison, the [published bicycle audit](published_bicycle.md)
distinguishes quoted parameters from checked bounds. For a scalar cyclic
seed pair, [quotient methods](../../constructions/cyclic/distance/README.md)
can use additional structure.
