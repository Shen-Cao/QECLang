# Logical coordinates for scalar cyclic lifts

[Documentation](../../README.md) / [Constructions](../README.md) / [Cyclic quotients](README.md)

The `cyclic-quotient` commands accept arbitrary binary polynomial support lists in two scalar seeds over one cyclic group. Both sectors get a checked pair of polynomial coordinates for each closed physical error. A zero pair identifies a stabilizer. A nonzero pair identifies a logical class and can be synthesized as a physical operator with an explicit anticommuting partner. The calculation also gives both check ranks and the number of encoded qubits. [Derivation and physical row conventions](../../../report/sections/cyclic_quotient.tex).

## Check a construction and a residual

The example is the 126-qubit generalized bicycle code A2 in Appendix B of Panteleev and Kalachev. The manifest reverses the first polynomial's exponents to convert the paper's first-column convention to QECLang's row ordering. Both ordered check matrices have rank 49, giving 28 logical qubits. [Example manifest](../../../examples/constructions/generalized_bicycle_a2.json) · [Published construction](https://arxiv.org/pdf/1904.02703#page=20).

```sh
mkdir -p output
qeclang cyclic-quotient certify examples/constructions/generalized_bicycle_a2.json \
  --format certificate > output/a2-chart.json
qeclang cyclic-quotient check examples/constructions/generalized_bicycle_a2.json output/a2-chart.json
qeclang cyclic-quotient classify examples/constructions/generalized_bicycle_a2.json \
  output/a2-chart.json examples/paulis/a2_z_check.json > output/a2-residual.json
qeclang cyclic-quotient inspect-residual examples/constructions/generalized_bicycle_a2.json output/a2-residual.json
```

The sample Pauli is the first Z-check on the original sites. Its syndrome and quotient coordinates vanish. The receipt includes a stabilizer multiplier that reconstructs the supplied word from the original generator rows. Passing `--correction FILE` classifies the error after applying a correction in the same site ordering. A residual with a nonzero syndrome reports the violated checks. [Physical input](../../../examples/paulis/a2_z_check.json).

## Synthesize and use a physical witness

Polynomial coordinates are written in canonical lowercase hex. Bit `j` represents the coefficient of `x^j`. Use two words reduced modulo the selected sector divisor. In the A2 example the X and Z divisors are `0x4e1f` and `0x7c39` respectively. Both have degree 14. Each sector therefore has 28 binary logical coordinates organized as two polynomial words.

```sh
qeclang cyclic-quotient synthesize examples/constructions/generalized_bicycle_a2.json \
  output/a2-chart.json --sector z --coordinates 0x0 0x1 > output/a2-logical.json
qeclang cyclic-quotient inspect-logical examples/constructions/generalized_bicycle_a2.json output/a2-logical.json
qeclang cyclic-quotient native examples/constructions/generalized_bicycle_a2.json \
  output/a2-logical.json --format program > output/a2-witness-program.json
qeclang run output/a2-witness-program.json > output/a2-witness-run.json
qeclang run output/a2-witness-program.json --inspect output/a2-witness-run.json
```

This Z representative has weight 20. Odd physical overlap with a closed X operator proves nontriviality. On the native workflow, this gives a sector-distance upper bound of 20. The published distance of eight applies to the lightest logical in the code. Changing quotient coordinates or adding a stabilizer can change the weight. A zero-coordinate request returns the empty representative. Native witness export requires a nonzero class.

## Evidence and limits

The structural certificate binds both polynomial charts to the original construction fingerprint. The chart checker verifies ordinary polynomial factorizations and Bézout identities, including normalization of the coefficients. This also works for even cyclic orders where `x^L+1` has repeated factors. Residual inspection independently computes physical syndromes and checks the reconstruction of each closed block. Logical inspection checks both original physical syndromes and odd overlap.

`--max-order` and `--max-terms` govern the admitted cyclic ring and total seed terms. `--max-steps` caps arithmetic work. The packed polynomial representation can require storage proportional to the cyclic order even for sparse exponents. `--max-input-sites` and `--max-output-sites` bound site lists. Native export separately caps packed axes, matrix payload, physical witness bits and lift-comparison work. Resource refusals release no unchecked mathematical claim. The binomial period-basis backend remains available for exact distance on its two-term domain. [Physical validation and measured costs](validation.md) · [Binomial distance](../binomial/distance.md).
