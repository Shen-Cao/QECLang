# Testing inequivalence with stabilizer supports

[Documentation](../../README.md) / [Analysis](../README.md) / [Catalog](README.md)

The two [distance-eight optima](../../constructions/domains/optimum_validation.md) in the order-24 example have the same length, logical dimension and distance. They also have the same number of minimum-weight stabilizers. A difference in how those stabilizers overlap rules out any transformation between these codes by a product of single-qubit unitaries and a permutation of physical qubits.

## Reproduce the comparison

```sh
mkdir -p output
spec=examples/domains/a3_divisor.json
qeclang cyclic-domain select "$spec" 29973 --format construction > output/published.json
qeclang cyclic-domain select "$spec" 180505 --format construction > output/sampled.json
qeclang stabilizer-support compare output/published.json output/sampled.json > output/supports.json
qeclang stabilizer-support inspect-comparison output/published.json output/sampled.json output/supports.json
```

Each code has 48 nonidentity stabilizer elements of minimum weight eight. There are 1,128 unordered pairs of distinct such elements.

| Common qubits in the two supports | Published position 29973 | Sampled position 180505 |
|---:|---:|---:|
| 0 | 408 | 360 |
| 1 | 240 | 288 |
| 2 | 408 | 456 |
| 4 | 72 | 0 |
| 6 | 0 | 24 |

The result is `inequivalent` with criterion `intersection_histogram`. This refers to the physical code subspaces under the stated transformations. It does not establish that the sampled code is new to the literature.

## What is invariant?

For a code projector divided by its trace, expand in Pauli strings. Group the coefficients by the exact set of qubits on which a string acts nontrivially. Conjugating a qubit by a unitary rotates the traceless part of its operator space and fixes the identity. Thus each support's squared coefficient norm is invariant under a product of single-qubit unitaries. A site permutation simply relabels the sets.

For a stabilizer code, the expectations of the unsigned Pauli strings are zero or ±1. The squared norm for a support is therefore the number of stabilizer group elements with precisely that support. Comparing unordered pair overlap sizes removes the need to know a matching permutation. [Derivation](../../../report/sections/support_invariants.tex) · [Van den Nest, Dehaene and De Moor on local invariants of stabilizer codes](https://arxiv.org/abs/quant-ph/0404106).

A stabilizer of minimum positive weight is an element of the full generated group. It can be a product of several supplied checks. Its weight has a different meaning from the code distance, which minimizes over nontrivial logical operators. For a code with only the identity stabilizer the minimum stabilizer weight is null.

## API and limits

The Python functions in `qeclang.analysis.stabilizer_support` accept `CSSCode` and signed `StabilizerCode` instances. The CLI accepts these records and scalar cyclic construction JSON. For construction input it checks the ordered binary lowering before computing the profile.

- `certify_support_profile` and `check_support_profile` correspond to `profile SOURCE` and `inspect SOURCE RECEIPT`.
- `certify_support_comparison` and `check_support_comparison` correspond to `compare LEFT RIGHT` and `inspect-comparison LEFT RIGHT RECEIPT`.

A valid comparison can be `inequivalent` or `unresolved`. Matching invariants are inconclusive. Inspection returns `checked` and identifies the verified conclusion as `result_status`. The exact physical supports are hexadecimal masks with qubit zero at the least significant bit. Identical supports can have multiple stabilizer elements. The histogram counts pairs of distinct elements, including pairs on identical supports.

The CSS traversal visits each nonzero word in each pure row space once. A minimum mixed stabilizer must be the product of two minimum pure words with identical support. Such a support contributes three elements. The signed path traverses all nonidentity symplectic labels. It can cost substantially more on an equivalent presentation that has lost its CSS structure.

`SupportLimits` bounds dimensions and payload per source, and caps the distinct minimum supports per profile. The comparison shares its `max_words`, `max_steps` and `max_pairs` allowances across both codes. The pair counter charges one overlap per distinct support pair and one extra group for each support containing duplicates. The reader uses a separate `max_table_entries` ceiling for the smaller half of a binary space. Even when the emitted certificate is small, independent replay still traverses the complete spaces. A refusal gives no partial inequivalence claim.

## Validation

The [benchmark](../../../scripts/benchmark_stabilizer_support.py) at `cb9841f` checked all 340 cyclic seed pairs through order four using explicit signed group multiplication. Their 55,440 nonidentity elements gave the same minimum profiles as 7,320 pure-space visits. The campaign also covered signed local Clifford rotations, generator phases, repeated supports, 10 quota and mutation controls, and a pair of different higher-weight spectra left unresolved by the minimum profile.

Exact rational rotations on Bell and five-qubit examples preserved the squared Pauli coefficient sums in every support sector. These checks used a non-Clifford product rotation and integer arithmetic with a common denominator. They test the mathematical invariant independently of binary variable elimination.

For the two 48-qubit codes, the producer traversed 8,388,604 pure words in Gray order. The independent reader eliminated the supplied rows from the opposite pivot direction and traversed a product of half spaces with a peak table of 1,024 entries. A third implementation recursively combined the first 21 independent raw generators of each sector and confirmed that the minimum elements were exactly the 24 supplied pure checks per sector with no coincident X and Z minimum supports. The comparison receipt occupied 2,779 canonical JSON bytes. All cases passed on CPython 3.12.12.

```sh
PYTHONPATH=src python scripts/benchmark_stabilizer_support.py > output/stabilizer-support.jsonl
```
