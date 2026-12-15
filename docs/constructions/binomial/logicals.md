# Minimum physical logicals and conjugates for cyclic binomial codes

[Documentation](../../README.md) / [Constructions](../README.md) / [Binomial codes](README.md)

The structural distance certificate can be turned into a Pauli operator on the original physical qubits. Choose an X or Z sector and a connected component. The producer emits a logical of weight equal to the verified sector distance and an opposite-sector conjugate of minimum weight among all operators that anticommute with that chosen logical. A conjugate can be much heavier than the primary. One 204-qubit example has a weight-three logical whose lightest conjugate weighs 51. [Exact distance certificate](distance.md) · [Physical and lattice derivation](../../../report/sections/binomial_logicals.tex).

## Representation and replay

For supports `A={a₀,a₁}` and `B={b₀,b₁}` at order `L`, the component index ranges from zero through `gcd(L,a₁−a₀,b₁−b₀)−1`. Physical sites in the first block have indices `0…L−1`, and site `j` in the second block has index `L+j`. Each sparse certificate carries the original distance evidence, the sector and component, signed period vectors for the primary and conjugate, their weights and the physical support indices. The two seed offsets affect which sites appear in the support.

The sparse reader checks the syndrome using the original binomial incidences. It checks the component and winding of the supplied support, the nontrivial primary class and its certified weight. For a supplied conjugate it also checks the opposite syndrome, minimum weight and odd physical overlap. An `operator_only` result retains a verified primary and the computed minimum conjugate weight and winding when the conjugate support would exceed the output allowance. Its conjugate support is absent. The native bridge needs both supports and checks the ordered physical rows before issuing a portable `css_logical` certificate. In a native workflow that certificate establishes a physical upper bound. The structural calculation supplies the matching lower bound.

```sh
mkdir -p output
qeclang binomial-distance certify examples/constructions/binomial_13.json \
  --format certificate > output/distance.json
qeclang binomial-logical produce examples/constructions/binomial_13.json output/distance.json \
  --sector x --component 0 --format certificate > output/sparse-logical.json
qeclang binomial-logical check examples/constructions/binomial_13.json output/sparse-logical.json
qeclang binomial-logical native examples/constructions/binomial_13.json output/sparse-logical.json \
  --format program > output/native-witness-program.json
qeclang run output/native-witness-program.json > output/native-witness-run.json
qeclang run output/native-witness-program.json --inspect output/native-witness-run.json
```

## Physical census

The campaign evaluates every ordered pair of two-term supports at every cyclic order from two through eight. Each of the 1,596 presentations is checked in every connected component and in both sectors. The physical distance oracle builds literal CSS checks, closes the stabilizer spans, and searches by support weight. It verifies primary optimality separately in X and Z.

For each emitted primary the conjugate oracle searches in the original physical coordinates. In each block it enumerates all `2^L` binary masks, groups them by their full syndrome and intersection parity with the primary, and keeps a lightest mask per group. A pair of half-block masks forms a conjugate exactly when their syndromes coincide and their parity bits differ. The block weights add. Minimizing over matching groups therefore tests the complete physical search space with at most 512 half masks per witness. This oracle has no winding or lattice input.

| Order | Component/sector witnesses | Strictly lighter conjugates than the generic GF(2) witness solver |
|---:|---:|---:|
| 2 | 2 | 0 |
| 3 | 18 | 0 |
| 4 | 80 | 0 |
| 5 | 200 | 70 |
| 6 | 558 | 120 |
| 7 | 882 | 420 |
| 8 | 1,920 | 576 |
| **All** | **3,660** | **1,186** |

All 3,660 pairs satisfied both native CSS syndrome checks and odd physical overlap, agreed with the two independent minimum-weight searches, and survived export and rechecking as portable native witnesses. Within a sector, different component pairs occupied disjoint physical sites. The conjugate oracle visited 1,295,920 half masks and evaluated 328,778 matching signature pairs.

The general `certify_css_logical` solver finds a conjugate for the same physical primary by solving the syndrome equations plus an odd-overlap equation. It returned an equally light witness in 2,474 cases. Summed over the census its conjugates contained 19,484 sites, compared with 15,880 for the optimum. In 2,960 cases even the optimal conjugate was heavier than its primary. The comparison evaluates that particular deterministic GF(2) solver and these ordered presentations.

The source and driver at commit `89faa3a` reproduced the entire census on CPython 3.12.12. Summed over its 3,660 witnesses, sparse production took 277.1 ms, sparse inspection 254.9 ms and native export with the packed presentation supplied 744.6 ms. The independent half-block search took 1,120.3 ms and the general dual solve took 140.2 ms. These are single-run observations with different verification and optimality requirements. The timers cover those calls and exclude manifest setup, the independent primary-distance search and JSON emission.

## A physically checkable minimum conjugate of weight 51

Consider `L=102`, `A={0,1}`, `B={0,100}`. The emitted X logical occupies sites 1, 103 and 104. A minimum Z conjugate occupies the 51 even sites in the second block, from 102 through 202. It intersects the primary only at 104. Both syndromes vanish. For the corresponding Z primary and for both sectors of the translated seeds `A={34,35}, B={1,101}`, the minimum weights were again three and 51.

To check the lower bound on conjugate weight directly, translate the actual primary within both site blocks by each even shift from zero through 100. The checker verified that the 51 supports are disjoint and the XOR of each translate with the original belongs to the appropriate stabilizer row span. A syndrome-free conjugate pairs equally with all these homologous primaries. Odd overlap with the chosen primary forces at least one site in each disjoint support. The weight-51 conjugate attains this bound. The general GF(2) baseline returned weight 102 in the X-primary cases and 51 in the Z-primary cases.

## Sparse output limits

The campaign allows 4,096-bit integers, 100,000 arithmetic groups, 128 edge visits and 128 emitted indices per primary/conjugate pair. The packed bridge allows axes up to 204, 100,000 matrix payload bits, 512 bits across the two packed Pauli words, and 100,000 lift-comparison units. The native and sparse limits describe different costs.

* At odd order `L=2²⁰⁴⁸+1`, both steps are one. Each sector retained a two-site minimum primary, with minimum conjugate weight `L`. The producer emitted only the two primary indices. The reader checked the partial certificate and the native bridge reported the missing explicit conjugate.
* With `g=2⁵¹¹+1`, `L=2g`, `A={5,5+g}` and `B={11,11+g}`, the campaign selected component `g−1` in both sectors. Each pair needed only four indices, two for each support. The sparse reader checked the pair. The packed bridge reported its axis refusal before lowering.

The huge cases ran with whole-lift and ring-matrix packed and sparse lowering disabled. The controls rejected a changed primary site, a false claimed minimum conjugate weight, and a malformed partial certificate submitted for native export. Zero producer arithmetic allowance, an index limit below primary weight and a zero-index reader limit retained their budget refusals.

```sh
mkdir -p output
PYTHONPATH=src python scripts/benchmark_binomial_logicals.py > output/binomial-logicals.jsonl
```

The JSONL records include the exact supports, sparse and native decisions, independent physical witnesses and work counts, arbitrary native duals, quotas, stage timings and source identities. A complete run counts 3,660 census cases, four skew cases, four huge sparse cases and six refusal or corruption controls. The summary checks the full cohort and source stability. Comparisons with an exact general physical oracle cover the small census and the four skew cases. The huge cases rely on the symbolic distance and conjugate derivations and sparse physical verification.
