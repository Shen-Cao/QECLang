# Validating cyclic divisor domains

[Documentation](../../README.md) / [Constructions](../README.md) / [Divisor domains](README.md)

The index and independent counting procedure recovered the order and populations of 1,618 small specifications and the positions of six published lifts. The [construction rule](indexing.md) sets a logical dimension floor. In 2,654 of the 9,611 small indexed pairs, the measured dimension exceeded that floor.

## Exhaustive small domains

For every order from one through six, the oracle divides the binary modulus by every monic polynomial with constant term one. For each divisor it considers all ordered pairs of support weights, including zero, with both anchor conventions. Literal support enumeration and ordinary polynomial division determine the individual lists. Their lexicographic Cartesian product gives a direct reference for rank and selection.

| Order | Specifications | Empty | Pair positions | Choice certificates |
|---:|---:|---:|---:|---:|
| 1 | 16 | 6 | 10 | 10 |
| 2 | 54 | 26 | 35 | 33 |
| 3 | 128 | 78 | 124 | 75 |
| 4 | 250 | 154 | 461 | 148 |
| 5 | 288 | 188 | 1,660 | 175 |
| 6 | 882 | 616 | 7,321 | 458 |
| **Total** | **1,618** | **1,068** | **9,611** | **899** |

Each population, including zero, was verified independently. For every pair position the oracle compared the selected lift and inverse index, computed the binary ranks and checked every physical row against the literal first-column construction. Each nonempty specification additionally exercised full choice production and inspection at the first and last distinct indices. A source can occur in more than one domain.

## Recovering published inputs

For each [published first-column pair](../cyclic/validation.md), the experiment uses the verified Z-sector common gcd as D. It requires an anchor in each support and preserves the original weights. The single-support reference visits every anchored tuple of the required weight and computes its polynomial residue. It records the two positions without constructing the full product of support lists.

| Input | Order | D | Supports per seed | Admitted pairs | Pair index | Unconstrained anchored pairs |
|---|---:|---|---:|---:|---:|---:|
| A1 | 127 | `0x5727` | 630 | 396,900 | 149,884 | 100,182,583,265,625 |
| A2 | 63 | `0x7c39` | 30 | 900 | 34 | 311,191,044,025 |
| A3 | 24 | `0x9` | 427 | 182,329 | 29,973 | 3,136,441 |
| A4 | 23 | `0x3` | 1,540 | 2,371,600 | 1,167,378 | 2,371,600 |
| A5 | 90 | `0x2b` | 7,108 | 50,523,664 | 34,559,426 | 12,896,782,096 |
| A6 | 450 | `0x2000001` | 63,104 | 3,982,114,816 | 2,004,328,106 | 224,574,920,958,976 |

The A2 constraint reduces the pair count by a factor of about 346 million. A4 shows the opposite extreme. Every weight-four polynomial has even parity and already vanishes modulo `1+x`. These are population ratios. They do not measure runtime speedups, numbers of inequivalent codes, or the probability of finding a better code. A code with the same dimension can have a different gcd and fall outside the chosen domain.

For A6 the producer charged 302,217 groups to prepare the shared support table. The independent reader counted the population in 302,200 groups. Checking both ranks of the selected pair required 603,956 groups plus a separate quotient verification. The large single-support oracle was outside these counters.

## Repeated factors and distance

At order 512 the divisor `D = 1 + x^256` obeys `D² = 1 + x^512`. Divisibility means each exponent modulo 256 occurs evenly. An anchored weight-four support must therefore be `{0,j,256,256+j}` for exactly one j between 1 and 255. The domain contains 65,025 pairs, compared with 488,782,013,812,225 anchored pairs of the same weights without the divisor. The guaranteed floor is 512 logical qubits. The first, middle and last pairs encode 514, 768 and 514 logical qubits respectively.

All these pairs have distance two. The word `(D,0)` is closed because the first syndrome pattern is a multiple of D and the modulus is D². The first block of every Z stabilizer is divisible by `D(1+x)` since the second seed is `D(1+x^j)` and the modulus also has this factor. D itself lacks that extra factor, so the pair is a nontrivial logical. Nonempty columns exclude weight one. The example illustrates why high dimension needs a separate metric analysis.

## Reproduction

```sh
mkdir -p output
PYTHONPATH=src python scripts/benchmark_cyclic_domain.py > output/cyclic-domain.jsonl
```

The frozen campaign at `28d4cd8` passed the small census, all six published reconstructions, the repeated-root control and eight alteration or refusal checks on CPython 3.12.12. The record includes the domain policies, source hashes, native rank histograms, certificate sizes, per-stage work and timings. The indexed and checked paths ran with binary lowering disabled. The physical reference used a separate budget.
