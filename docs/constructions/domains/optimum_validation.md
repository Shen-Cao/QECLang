# Validating the maximum-distance certificate

[Documentation](../../README.md) / [Constructions](../README.md) / [Divisor domains](README.md)

The [optimizer](optimum.md) obtained two checked certificates for a maximum of eight over the [A3 divisor domain](../../../examples/domains/a3_divisor.json). One starts from a published position. The other uses bounded sampling with no index supplied. The specification itself was chosen from the published example, so this is a test of search within a known domain.

## Automatic and indexed results

The experiment at `79e31dd` fixes the domain draw seed at 104729, with up to 16 distinct indices, 150,000 production steps per lift and 1,000,000 total. It has a separate indexed A2 control with one sampled physical region. Results include an independently inspected search record and a separate check of the retained proof where available.

| Input | Pair count | Selected index | Trials | Portfolio steps | Member interval | Maximum interval |
|---|---:|---:|---:|---:|---|---|
| A3 sampled | 182,329 | 180,505 | 9 | 497,840 | [8,8] | [8,8] |
| A3 indexed | 182,329 | 29,973 | 1 | 133,897 | [8,8] | [8,8] |
| A2 indexed | 900 | 34 | 1 | 149,989 | [4,8] | [4,22] |
| A2 indexed, one region | 900 | 34 | 1 | 79,644 | [8,8] | [8,22] |
| Repeated factor at order 512 | 65,025 | 0 | 1 | 6,410 | [2,2] | [2,2] |

The A3 sampled distances were 5, 4, 4, 6, 4, 6, 6, 5 and 8. The selected native seed exponents are `A={0,1,3,7}` and `B={0,8,17,18}`. Both syndrome patterns vanish modulo `1+x³`. The domain ceiling comes from a word at sites 0, 3, 6, 9, 12, 15, 18 and 21. The selected lift has two rank-21 checks and six logical qubits. Sparse branching excluded through seven. Inspection used 1,582 choice groups, 262 chart groups, 37 ceiling groups and 74,429 workflow exclusion steps, with other work counters recorded separately. The portable proof used 29,167 canonical JSON bytes.

The indexed and sampled constructions have different row-space sums. Stacking their X and Z checks as ordinary binary matrices gives ranks 34 and 28 respectively. Generator changes within each sector and a common permutation of qubits preserve this rank. The [minimum stabilizer support comparison](../../analysis/catalog/stabilizer_support.md) also rules out arbitrary single-qubit unitaries combined with a permutation. Neither result establishes novelty.

```python
from qeclang.algebra import BinaryMatrix
from qeclang.constructions.cyclic_domain import CyclicDivisorSpec, build_cyclic_domain

domain = build_cyclic_domain(CyclicDivisorSpec(24, 9, 4, 4))
for position in (29973, 180505):
    code = domain.select(position).lower()
    print(position, BinaryMatrix(code.hx.rows + code.hz.rows, code.n).rank())
```

On A2 the smaller regional allocation left enough work for a complete depth-seven exclusion. Although this proves the chosen member has distance eight, the [common ceiling](distance_validation.md) is 22. A [separate affine coverage proof](coverage_validation.md) establishes that this member maximizes distance.

## Exhaustive controls

The independent oracle enumerated 630 pair positions across 448 specifications through order four, formed the binary generator spans, and checked distances directly in both sectors. Of the specifications, 264 were empty, 66 contained only zero-dimensional codes and 118 had finite maxima. The finite maxima were one in 80 cases and two in 38 cases. The optimizer returned 96 proved optima, 20 bounded results, 264 empty counts, 20 searches without a positive incumbent and 48 cases with no applicable domain bound. All checked endpoints were consistent with the physical oracle.

An additional order-six domain with two and four terms had 14 members of distance two, 28 of distance three and eight of distance four. Sampling selected a distance-three code and reported a maximum interval of [3,6], consistent with the exact maximum of four. In a second order-six control with two weight-three supports and no prescribed factor, 84 members had zero logical dimension and 16 had distance two. The common-bound method reported `unavailable`.

## Reproduction

```sh
mkdir -p output
PYTHONPATH=src python scripts/benchmark_domain_optimum.py > output/domain-optimum.jsonl
```

The full campaign passed all 448 census specifications, two order-six comparisons, five larger trials and six alteration or quota controls on CPython 3.12.12. The automatic arm receives no feedback from the indexed trials. An optimizer proof establishes the declared maximum interval by its premises, independent of the search history.
