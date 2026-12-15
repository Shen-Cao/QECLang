# Analyze one copy of a repeated cyclic construction

[Documentation](../../README.md) / [Constructions](../README.md) / [Cyclic quotients](README.md)

For a scalar binary cyclic lift, `cyclic-components factor` identifies identical summands from the seed exponents. If there are `copies` summands, the two check ranks and the number of logical qubits multiply by `copies`. A finite X, Z or full Pauli distance equals the corresponding component distance. The certificate records enough information to locate each original data qubit and check row. [Derivation](../../../report/sections/cyclic_quotient/components.tex).

## A 120-qubit example

The example has cyclic order 60 and seed supports `[1,53,57]` and `[2,6,14,18]`. Subtracting the two origins leaves differences divisible by four. Dividing by four gives the 30-qubit component with supports `[0,13,14]` and `[0,1,3,4]` at order 15. Its parameters are `[[30,4,3]]`, so the original code has parameters `[[120,16,3]]`. [Parent manifest](../../../examples/constructions/four_shifted_copies.json) · [Component distance proof](distance/code_distance.md).

```sh
mkdir -p output
parent=examples/constructions/four_shifted_copies.json
qeclang cyclic-components factor "$parent" --format certificate > output/four-copies.json
qeclang cyclic-components check "$parent" output/four-copies.json
qeclang cyclic-components distance "$parent" --factor output/four-copies.json > output/four-distance.json
qeclang cyclic-components inspect-distance "$parent" output/four-distance.json
```

To reuse an earlier analysis, supply the new parent's factor certificate and the saved child evidence to `transport`. The command also accepts a previous component-distance receipt as the container for that evidence. It independently verifies the normalized child and its proof before transporting the result.

```sh
qeclang cyclic-components transport "$parent" output/four-copies.json output/four-distance.json
```

## Original physical coordinates

The copy number and local labels start at zero. The qubit map preserves the VV and CC blocks. Its two origins differ, and CC indices include the block offset. In copy 3, local qubit 14 wraps to parent qubit 0, while local qubit 15 maps to parent qubit 61.

```sh
qeclang cyclic-components embed "$parent" output/four-copies.json --component 3 --kind qubit --labels 14 15
qeclang cyclic-components project "$parent" output/four-copies.json --kind qubit --labels 0 61
```

Embedding returns a sorted parent support. Projection returns a copy number and local label for each supplied parent label in its original order. Use `--kind x_check` or `--kind z_check` for the measured check rows. The construction certificate binds both seed origins and verifies maximality of the common exponent divisor. Further decompositions under other code equivalences are a separate question.

## Workflow and analysis budgets

```sh
qeclang cyclic-components factor "$parent" --format program > output/component-program.json
qeclang run output/component-program.json --max-axis 0 --max-matrix-bits 0 > output/component-run.json
qeclang run output/component-program.json --max-axis 0 --max-matrix-bits 0 --inspect output/component-run.json
```

The lowering returns one symbolic component. Subsequent program operations analyze that component. The checked relation separately identifies its parent and multiplicity. The standalone distance tool performs the rank and distance transport. With the automatic backend, empty or unit seeds have analytic cases, two binomials admit a period-lattice proof, and general scalar seeds use the cyclic quotient and orbit search. A component with zero logical qubits has no finite distance. When both supports are nonempty and the code has logicals, every one-site X or Z error violates a check, giving a distance lower bound of two.

Factorization and label mapping have their own integer-width, term, arithmetic and support-size limits. The polynomial order ceiling in the orbit backend applies to the component. A bounded child result gives bounds on the parent. If the child backend cannot establish parameters, the decomposition alone still identifies the copies. In that case `inspect-distance` can verify the factor relation and reports `factor_only` in its `evidence` field. Each inspector reports its own work. `distance` and `transport` return exit code 2 when a finite distance remains unresolved. [Validation on finite and large constructions](component_validation.md).
