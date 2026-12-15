# Classifying decoder residuals on binomial tori

[Documentation](../../README.md) / [Constructions](../README.md) / [Binomial codes](README.md)

Given a sparse Pauli error and an optional correction, QECLang computes the residual's weight, its syndrome in the original check order, and its logical class on each occupied torus component. This distinguishes a correction that restores the encoded state from one that matches the syndrome and leaves a logical operator. For example, on the 48-qubit rectangle, Z on sites 0, 6, 12 and 18 has zero syndrome and wraps once around the first torus direction. Using the same Pauli as correction gives the empty residual. [Component and site conventions](product_logicals.md) · [Residual derivation](../../../report/sections/binomial/residuals.tex).

```sh
mkdir -p output
qeclang binomial-distance certify examples/constructions/binomial_rectangle.json \
  --format certificate > output/rectangle-distance.json
qeclang binomial-residual classify examples/constructions/binomial_rectangle.json \
  output/rectangle-distance.json examples/paulis/rectangle_z_loop.json > output/rectangle-residual.json
qeclang binomial-residual check examples/constructions/binomial_rectangle.json output/rectangle-residual.json
qeclang binomial-residual classify examples/constructions/binomial_rectangle.json \
  output/rectangle-distance.json examples/paulis/rectangle_z_loop.json \
  --correction examples/paulis/rectangle_z_loop.json
```

Each Pauli has sorted X and Z support arrays. A site in both arrays carries Y and counts once in the physical weight. Correction uses symmetric difference within each sector, ignoring global phase. A nonzero syndrome returns `detectable`, with the actual violated X and Z check rows and no logical-class assignment. For a closed residual, the output is `stabilizer` if every component class vanishes, or `logical` otherwise. Each listed component carries two X bits and two Z bits expressed in the canonical Hermite period basis `[(a,0),(b,c)]`. Equivalent reduced bases from the input distance proof give the same reported coordinates.

## Independent finite comparisons

The producer accumulates mod-two edge contributions using a section that assigns grid coordinates to group vertices relative to their coset anchors. The receipt inspector independently follows closed physical trails and reduces their windings. The finite reference in the experiment uses a third calculation. It finds the canonical periods by testing translations directly in the finite group, constructs physical X and Z loops for both periods at every component anchor, and checks their literal CSS syndromes, total dimension and complete physical intersection matrix. On each closed Pauli, intersections with the opposite-sector period loops give the two bits in each component. Direct stabilizer row-space membership and the physical syndrome also have to agree.

For joint enumeration, every pair of packed X and Z masks occurs. For pure-sector enumeration, every X mask and every Z mask occurs, counting identity once. On alternating trials the same intended residual is supplied through a nonzero correction that has both X and Z support. The producer, inspector and physical oracle agreed on every syndrome row, physical weight, canonical basis, classification and component-bit list.

| Source | Residuals tested | Detectable | Stabilizer | Logical |
|---|---:|---:|---:|---:|
| Cyclic order 2, four qubits, all Paulis | 256 | 192 | 4 | 60 |
| Translated diagonal on Z₂ × Z₂, eight qubits and two components, all Paulis | 65,536 | 61,440 | 16 | 4,080 |
| Translated cyclic order 5, ten qubits, pure sectors | 2,047 | 1,920 | 31 | 96 |
| Translated Z₂ × Z₃ rectangle, 12 qubits, pure sectors | 8,191 | 7,936 | 63 | 192 |
| **Total** | **76,030** | **71,488** | **114** | **4,428** |

On a disconnected order-`(4,4)` geometry, two stabilizer-equivalent parallel Z loops in the same component cancel in homology. Moving one loop into a different component gives two distinct nonzero Z classes, each `[1,0]`. Mixed X and Z loops gave component 0 the class `x=[0,1], z=[1,0]`. Products of stabilizer generators gave the trivial class. A deliberately wrong-syndrome correction gave a detectable residual. Swapping two equal-length reduced basis vectors in an independently accepted square-torus distance certificate preserved the Hermite basis and the complete logical-bit list.

## Ideal memory experiment

The decoder uses the 48-qubit `Z₄ × Z₆` rectangle with perfect syndrome measurements. Independent sites receive I with probability `1−p` and X, Y or Z with probability `p/3` each. Both CSS decoders use binary prior `2p/3`, parallel normalized min-sum with scale 0.8, damping zero, clip 50 and at most 20 iterations, followed by order-zero ordered-statistics decoding when needed. Each fallback allows the full 24-by-49 augmented system. Each supplied correction is checked against both physical syndromes, and every residual is independently compared with a complete validated native logical frame.

| Physical p | Seed | Trials | Successful blocks | Logical failures | Decoder refusals | X/Z sectors using OSD0 |
|---:|---:|---:|---:|---:|---:|---|
| 0.04 | 104723 | 256 | 246 | 10 | 0 | 26 / 30 |
| 0.10 | 130363 | 256 | 197 | 59 | 0 | 111 / 107 |
| 0.10, zero-iteration/zero-OSD control | 130363 | 256 | 3 | 0 | 253 | 0 / 0 |

At `p=0.04`, zero-based shot 42 had physical X support `[1,13]` and Z support `[13,19]`. The decoder returned X support `[1,13]` and Z support `[1,7]`. The remaining Z on `[1,7,13,19]` has weight four, zero syndrome and component-0 class `[1,0]`. The sparse classifier evaluates the supplied correction. It does not search for one.

The bounded control received the identical physical stream as the ordinary `p=0.10` run. It allowed no BP iterations and no packed OSD solve. Only three shots returned a correction. The other 253 are recorded as decoder refusals, with no recovery verdict attached to a missing correction. These are finite validation runs of residual semantics on one presentation and decoder policy.

## Repeated-subject cost

At commit `ca8b435` on CPython 3.12.12, the same 48-qubit rectangle and distance certificate were used for 256 additional empty residuals. There were no input sites, residual edges, located vertices or coordinate updates. Each producer call still charged 42 arithmetic groups and each inspection charged 30. Over the full decoder runs the producer charged the same 10,752 preparation groups per 256 shots, plus 910 coordinate units at `p=0.04` and 5,500 at `p=0.10`.

| 48-qubit rectangle, 24 rows per sector | Calls | Mean one-shot producer | Mean independent inspector |
|---|---:|---:|---:|
| Repeated empty input | 256 | 82.4 µs | 73.2 µs |
| Accepted corrections at `p=0.04` | 256 | 78.5 µs | 65.4 µs |
| Accepted corrections at `p=0.10` | 256 | 99.5 µs | 86.9 µs |

An already-prepared packed logical frame checked empty-residual triviality in a mean of 15.8 µs over 256 calls. That check returns a Boolean and its frame construction is excluded. The sparse timers cover the producer or inspector call, including the checks on the same source certificate in each call. They exclude decoding, the external oracle, aggregation and output. The empty workload took longer than the `p=0.04` workload in this capture. These single-run means do not isolate a performance gain from caching. The fixed arithmetic charges identify source and coordinate-section preparation as measurable candidates for reuse.

## Large sparse case and refusals

Let `T=2¹⁰²³+1`. On `Z₂ × Z₃ × Zₜ` with steps along the first two axes, a Pauli on the last of the `T` components has three X indices and two Z indices, with one shared site. Its weight is four. Both implementations verified zero syndrome and component `T−1` carrying `x=[0,1], z=[1,0]`. The producer charged 42 coordinate units and located four vertices, while the reader charged 21 and located two trail roots. Supplying the same Pauli as correction cancelled all five sector entries, yielding a checked zero residual without coordinate work. Both calculations ran with physical lowering disabled.

The census permits 4,096-bit integers, at most 16 factors, 100,000 arithmetic groups, 128 input-site entries and 2,048 coordinate units per call. The input-site cap applies before sector cancellation and counts X and Z entries separately. A nine-entry budget refused the ten entries from the cancelling error/correction pair. Changing the claimed component invalidated the saved receipt. Zero producer arithmetic and zero reader coordinate allowances returned budget refusals without a classification.

## Reproduction

```sh
mkdir -p output
PYTHONPATH=src python scripts/benchmark_binomial_residuals.py > output/binomial-residuals.jsonl
```

JSONL includes the fixed protocol, per-condition category and work counts, sample-stream and observation hashes, first receipts by category, and independently inspected control results. Each exhaustive observation is checked. The compact output avoids storing tens of thousands of near-identical certificates. A successful summary requires all conditions, 13 controls, the fixed empty-residual repeat, matching streams for the decoder refusal comparison and stable source hashes.
