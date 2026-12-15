# Mathematical foundations and API

[Documentation](../README.md)

Start with the representation that keeps the information your question
depends on. For example, a binary CSS code gives a chain complex with a
physical basis. Homology gives the logical dimension. The basis tells
you how many physical sites a representative touches.

| Question | Guide |
| --- | --- |
| Which data define a stabilizer, subsystem or more general code? | [Representations and lowering](design.md) compares the inputs, invariants and costs. |
| How do the CSS formulas give parameters and logical operators? | [Mathematical model](research.md) derives the chain, product and rank identities and links to the literature. |
| How do I encode those conventions in Python? | [API conventions](api.md) covers bit ordering, matrix shapes, Pauli phases and analysis results. |
| How do I specify an encoding or noise process directly? | [Finite channels](channels/README.md) covers Kraus maps, gauge preparation and recovery. |

For a small calculation, [build a hypergraph product](../start/examples.md#build-a-hypergraph-product-in-python)
and compare the middle Betti number with the number of logical qubits.
For symbolic seeds, continue to [structured constructions](../constructions/README.md).
