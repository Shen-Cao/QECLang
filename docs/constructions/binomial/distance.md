# Exact distance from two cyclic binomials

[Documentation](../../README.md) / [Constructions](../README.md) / [Binomial codes](README.md)

A scalar binary cyclic lifted product with exactly two nonzero terms in each seed admits a compact certificate for both CSS sector distances. For the 17 normalized constructions in the live search at orders 17 and 19, the structural calculation certifies every distance. The general depth-three assessment certified nine exact values and left eight intervals open. Both approaches agree with independent physical-support enumeration. [Search cohort](../../experiments/search/feedback.md) · [Derivation of the structural certificate](../../../report/sections/binomial_distance.tex).

## Certificate and conventions

For product groups, the same CLI accepts vector-valued exponents and emits a
product-specific certificate. Its reader checks the component count across all
group factors. [Product-group distance verification](abelian.md).

Write the seed supports as `A={a₀,a₁}` and `B={b₀,b₁}` in the cyclic group of order `L`. Let `p=a₁−a₀`, `q=b₁−b₀` and `g=gcd(L,p,q)`. The physical model retains `2L` qubits, with X and Z ranks `L−g` and `2g` logical qubits. Within each connected component both distances are the shortest nonzero Manhattan length in the period lattice `{(u,v) : pu+qv = 0 mod L}`.

The wire certificate contains the exact construction fingerprint, two signed integer basis vectors and seven claims. The checker verifies the congruences, the covolume `L/g` and the Gauss-reduction inequalities. These conditions reduce the norm minimum to four candidate vectors, up to sign. Checking needs neither a physical check matrix nor a search across `2L` sites. The fingerprint binds the original ordered seed description, so a translated manifest needs its own certificate or a verified transport. The four integers describing the basis certify the minimum through the structural theorem. This format concerns binary scalar cyclic binomials and does not encode a physical Pauli correction or decoder.

```sh
mkdir -p output
qeclang binomial-distance certify examples/constructions/binomial_13.json > output/binomial.json
qeclang binomial-distance check examples/constructions/binomial_13.json output/binomial.json
qeclang binomial-distance certify examples/constructions/binomial_13.json \
  --format program > output/binomial-program.json
qeclang run output/binomial-program.json --max-axis 0 --max-matrix-bits 0 > output/binomial-run.json
qeclang run output/binomial-program.json --max-axis 0 --max-matrix-bits 0 --inspect output/binomial-run.json
```

The standalone CLI admits a finite JSON manifest and checks a producer receipt or a bare certificate. `--max-input-bytes` caps each JSON input. `--max-integer-bits` bounds arithmetic inputs, basis coordinates and reported values through 4,096 bits, and `--max-steps` caps charged arithmetic groups. A workflow additionally has separate admission limits. For large compact lifts set `--max-lift-order` to at least `L`, `--max-symbolic-sites` to at least `2L` and `--max-program-integer-bits` to fit the certificate and `2L`, on both execution and inspection. `--max-lift-comparison-units` supplies the workflow's certificate-verification work budget. The packed axis and matrix budgets can stay zero.

## Exhaustive physical checks

For each order from two through eight, the campaign tries every ordered pair of two-element subsets. It builds literal X rows on `r+A` and `r−B` and Z rows on `r+B` and `r−A`, with the two site blocks distinct. The oracle closes the two finite stabilizer spans under XOR and enumerates physical supports by increasing weight. Each sector's first word with zero opposite syndrome outside its stabilizer span gives the exact distance. The oracle also derives both ranks and the dimension from the span sizes. No symbolic distance, physical permutation or earlier orbit result is used to skip any translation.

| Lift order | Ordered support pairs | Distance 2 | Distance 3 | Distance 4 |
|---:|---:|---:|---:|---:|
| 2 | 1 | 1 | 0 | 0 |
| 3 | 9 | 9 | 0 | 0 |
| 4 | 36 | 36 | 0 | 0 |
| 5 | 100 | 50 | 50 | 0 |
| 6 | 225 | 153 | 72 | 0 |
| 7 | 441 | 147 | 294 | 0 |
| 8 | 784 | 400 | 256 | 128 |
| **Total** | **1,596** | **796** | **672** | **128** |

All 1,596 fingerprints were distinct. The physical oracle tested 456,152 supports across both sectors. All seven reported quantities agreed for every input, including 229 descriptions with two noninvertible steps and 193 with multiple components. The certificates occupied 224–226 bytes of canonical JSON. Native production consumed 13–19 charged arithmetic groups, and certificate verification consumed 10–14. A group can include operations on multiword integers, so these counts do not measure bit complexity.

Six additional composite cases exercise cyclic steps that are both nonunits. Here `(p,q)` denotes the differences of the recorded, individually translated input supports. Even when neither step generates the whole cyclic group on its own, the pair can still generate it.

| Order | Steps | Components | Checked k | Checked sector distances |
|---:|---|---:|---:|---|
| 12 | (4, 9) | 1 | 2 | 3, 3 |
| 12 | (4, 6) | 2 | 4 | 2, 2 |
| 18 | (6, 9) | 3 | 6 | 2, 2 |
| 16 | (8, 8) | 8 | 16 | 2, 2 |
| 15 | (5, 6) | 1 | 2 | 3, 3 |
| 18 | (4, 6) | 2 | 4 | 3, 3 |

On the 17 normalized order-17/19 search representatives, the physical oracle again used 1,377,289 support candidates. The distance distribution was two codes at distance two, four at three, four at four, and seven at five. Symbolic production used 15–17 groups per case, verification 10–11, and each certificate took 228–229 bytes. The general assessment spent 31,512 exclusion-production units and its separate reader spent 24,924 exclusion-verification units. These counters measure different algorithms. At order 13, the general depth-three results `[4,5]` and `[4,6]` became exact four and five on the M12 control representatives.

## Large compact constructions

The published analytic reference is Proposition IV.1 of Arnault, Gaborit and Saussay. Its three families have `A={0,1}` and `B={0,q}`. Independent specific constructions and bounds establish their stated distances. [Primary paper, Section IV](https://arxiv.org/html/2507.21237v1#S4).

| Family | Lift order | q | Expected and checked distance |
|---|---|---|---|
| Square | `m²` | `m` | `m` |
| Even | `2m²` | `2m−1` | `2m` |
| Odd | `m²+(m+1)²` | `2m+1` | `2m+1` |

All three matched at `m=3, 17, 1024, 2³²+1, 2¹²⁷+1, 2⁵¹¹+1`. Each encoded two logical qubits. At the largest parameter the lift orders had 1,023 or 1,024 bits. Basis coordinates used up to 512 bits and the largest certificate occupied 2,221 bytes. These 18 structured instances needed 16–17 producer groups and 11 verifier groups apiece. The general bounded route returned an input-size refusal on the largest square case. A scaled square example with `m=2³¹+1`, order `210m²` and steps `(210,210m)` has 210 disjoint residue classes modulo 210. Each carries the same square code. Its certificate gave `k=420` and distance 2,147,483,649.

An additional arithmetic stress check uses consecutive Fibonacci numbers `P=Fᵢ, Q=Fᵢ₊₁`, steps `6P,6Q` and order `6(P+Q)`. The two steps are negatives modulo the order. The columns at a site's two block positions have the same syndrome, and each column is nonzero. Their weight-two sum has odd first-block parity while every stabilizer has even first-block parity, giving both sector distances two. Each cyclic difference connects six components, giving `k=12`. These inputs exercise long Euclidean division chains despite their short physical logicals.

| Fibonacci index | Order bits | Producer groups | Verifier groups | Certificate bytes |
|---:|---:|---:|---:|---:|
| 17 | 15 | 30 | 26 | 244 |
| 89 | 65 | 102 | 98 | 319 |
| 1,536 | 1,070 | 1,549 | 1,545 | 1,830 |

At index 1,536 a 100-step limit refused both production and independent checking. Other controls exercised zero steps, insufficient integer width, a monomial source, a singular basis, an altered claimed distance and a translated source paired with the original certificate. Every refusal or invalid record withheld all finite parameter claims.

## Reproduce the campaign

```sh
mkdir -p output
PYTHONPATH=src python scripts/benchmark_binomial_distance.py > output/binomial-distance.jsonl
```

The frozen capture used the code and driver at commit `d6e5ae3` with CPython 3.12.12. Summed across the 1,596 small cases, native production took 63.1 ms, native verification 46.2 ms and the physical reference 127.7 ms. Across the 17 search representatives those stages took 1.4 ms, 0.7 ms and 693.9 ms. The general assessment and subsequent score replay took 603.8 ms and 147.3 ms. These single-run timings depend on runtime and environment. They exclude process startup and JSONL emission.

JSONL retains every input, paired native receipt and inspection, physical or analytic reference, general-assessment status where requested, certificate size and per-stage nanoseconds. The symbolic calls run with the packed and sparse lowering entry points disabled. The small physical oracles run separately. The summary checks all 1,643 positive cases and ten controls and requires unchanged source and driver hashes. The finite checks validate this implementation on the specified inputs. Distance beyond these inputs relies on the mathematical derivation.
