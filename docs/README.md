# QECLang documentation

QECLang is a Python toolkit for constructing quantum error-correcting
codes, checking finite claims about them and comparing decoders.

**[Get started with the Steane code](start/README.md)** ·
[Runnable examples](start/examples.md) ·
[CLI commands](start/cli.md) ·
[Python conventions](foundations/api.md)

## Choose a starting point

| I want to… | Start here | Then try |
| --- | --- | --- |
| Run my first analysis | [Install and find a distance](start/README.md) | [Save and check a proof](start/first_workflow.md) |
| Understand the mathematics | [CSS codes as based chain complexes](foundations/research.md#based-chain-complexes-and-css-codes) | [What lowering preserves](foundations/design.md#layers-and-preservation-contracts) |
| Construct a code | [Build a hypergraph product](start/examples.md#build-a-hypergraph-product-in-python) | [Describe a family before choosing a lift](constructions/families.md) |
| Assess a candidate | [Read distance evidence](analysis/distance/README.md) | [Compare with known codes](analysis/catalog/README.md) |
| Audit a result | [Inspect a saved run](workflows/execution.md#independent-inspection-of-saved-evidence) | [Reuse checked evidence](workflows/archive/README.md) |
| Study recovery | [Choose a decoder](decoding/README.md) | [Compare on shared errors](experiments/memory/README.md) |
| Reproduce a result | [Browse finite results](project/results.md) | [Check the order-63 maximum](experiments/order_63/compact.md) |
| Contribute | [Set up development](project/development.md) | [Open research questions](project/roadmap.md) |

## Browse by topic

- [Getting started](start/README.md) covers installation, first runs and commands.
- [Foundations](foundations/README.md) explains representations, coordinate conventions and finite quantum channels.
- [Constructions](constructions/README.md) covers lifted products, binomial codes, cyclic quotients and searches with dimension constraints.
- [Analysis](analysis/README.md) covers rank, logical operators, distance bounds and code comparisons.
- [Workflows](workflows/README.md) explains programs, replay, independent inspection, archives and Lean proofs. Check a small CSS result with the [backend evidence reader](workflows/backend-evidence.md).
- [Decoding](decoding/README.md) distinguishes syndrome matching, minimum correction and logical recovery.
- [Experiments](experiments/README.md) collects search protocols, memory studies and the order-63 case study.
- [Project](project/README.md) describes implemented scope, results, development and the roadmap.

Unless a guide says otherwise, run examples from the repository root.
Paths in commands refer to that directory. Links in the text are relative
to the page you are reading.

[Repository](../README.md) · [Examples](../examples/) ·
[Research reports](../report/README.md) · [Lean project](../formal/README.md)
