# Distances of binomial codes on finite abelian groups

[Documentation](../../README.md) / [Constructions](../README.md) / [Binomial codes](README.md)

A scalar binary lift with two monomials in each seed admits a compact distance certificate over a product of cyclic groups. For example, the axis steps on `Z₄ × Z₆` define a 48-qubit code with two logical qubits and distance four. Replacing the steps by `(2,0)` and `(0,3)` on the same sites gives six components, 12 logical qubits and distance two. The calculation depends on the subgroup generated jointly by the two steps. These scalar lifts belong to the two-block group algebra construction. [Lin and Pryadko](https://arxiv.org/abs/2306.16400) · [Product-group derivation](../../../report/sections/abelian_binomials.tex).

Let `G` have order `N` and let `P,Q` be the differences of the canonically ordered exponents in the two supports. Write `H=⟨P,Q⟩` and `c=[G:H]`. Each of the `c` cosets carries a square torus, whose period lattice consists of integer pairs `(u,v)` satisfying `uP+vQ=0` in every cyclic factor. The physical code has `2N` qubits, rank `N−c` in each check sector, and `2c` logical qubits. Both sector distances are the length of the shortest nonzero lattice period in the Manhattan norm.

The producer intersects the coordinate congruences to construct a reduced basis. The reader computes the component index independently from the greatest common divisor of maximal minors of the matrix with the cyclic orders on its diagonal and extra columns `P,Q`. It checks membership of both basis vectors in every factor, their determinant and the reduction inequalities. The certificate binds the complete ordered construction, including its seed offsets and cyclic-factor order. The signed two-dimensional basis and all seven claims fit in a single portable record. [Cyclic predecessor and four-vector norm check](distance.md).

## Run a structural certificate

```sh
mkdir -p output
qeclang binomial-distance certify examples/constructions/binomial_rectangle.json \
  --format certificate > output/rectangle-distance.json
qeclang binomial-distance check examples/constructions/binomial_rectangle.json output/rectangle-distance.json
qeclang binomial-distance certify examples/constructions/binomial_rectangle.json \
  --format program > output/rectangle-program.json
qeclang run output/rectangle-program.json --max-axis 0 --max-matrix-bits 0 > output/rectangle-run.json
qeclang run output/rectangle-program.json --max-axis 0 --max-matrix-bits 0 --inspect output/rectangle-run.json
```

The sample completes both workflow execution and independent inspection with zero packed-matrix budget. Standalone `--max-factors`, `--max-integer-bits` and `--max-steps` control symbolic admission and arithmetic. For larger workflow inputs, `--max-lift-order` admits the largest cyclic order and `--max-lift-group-size` sets a separate ceiling for the total group order. Set `--max-lift-factors`, `--max-symbolic-sites` and `--max-program-integer-bits` to admit the factor count, the `2N` physical site count as symbolic metadata, and the certificate integers. Supply the bounds to both execution and inspection. The product wire schema is `qeclang.abelian_binomial_distance_certificate.v1`. The physical witness primitive can use this certificate on a selected component. [Physical component and winding checks](product_logicals.md).

## Finite census

For each of the five groups below, enumerate all ordered pairs of nonzero step vectors, allowing the two vectors to coincide. Test each pair with both seed origins zero, then again with fixed translated origins. In factor `i`, using zero-based indices, the second test starts the A support at `i+1` and the B support at `−i−1`, reduced modulo that factor's order. Wrapping across zero can reverse a support's canonical step orientation. The experiment retains such cases and the five duplicate manifests, giving 392 observations on 387 distinct inputs.

The physical oracle enumerates group coordinates lexicographically and builds `Hx=[A|B*]` and `Hz=[B|A*]` by literal coordinatewise addition and subtraction. Every row must match native packed lowering. A separate graph traversal finds the subgroup from the identity using the four signed steps. The oracle computes the two binary ranks by row elimination. It enumerates physical supports by weight and checks the opposite syndrome and membership in the same-sector row span. If a layer is interrupted, completed lighter layers give a lower bound and a checked logical from the physical kernel supplies an upper bound.

| Group | Step/origin observations | Distinct k values | Distance 2 | Distance 3 | Distance 4 |
|---|---:|---|---:|---:|---:|
| Z₂ × Z₂ | 18 | 2, 4 | 18 | 0 | 0 |
| Z₂ × Z₃ | 50 | 2, 4, 6 | 34 | 16 | 0 |
| Z₂ × Z₄ | 98 | 2, 4, 8 | 82 | 0 | 16 |
| Z₃ × Z₃ | 128 | 2, 6 | 32 | 96 | 0 |
| Z₂ × Z₂ × Z₂ | 98 | 4, 8 | 98 | 0 | 0 |
| **Total** | **392** | | **264** | **112** | **16** |

All 784 sector searches finished after 82,928 physical-support tests in total. The subgroup traversal checked 8,896 signed neighbor transitions and identified 196 disconnected observations. Multiplying the orders of `P` and `Q` overestimated the joint subgroup size in 148 cases. Multiplying the sizes of its separate coordinate projections overestimated it in 92 cases.

For example, take `P=(1,1)` and `Q=(1,3)` on `Z₄ × Z₄`. Each step has order four, and each coordinate projection has size four. The actual subgroup has eight elements. Its two components give `k=4`, with both sector distances four. A control supplying the ranks and dimension from a purported order-16 subgroup failed independent checking. With only one physical candidate per sector, the physical oracle retained the interval `[1,4]` in both sectors.

The nine additional geometries cover rectangular axes, shears, coupled coordinates, noninvertible steps, hidden components in three and four factors, and factors of order one. On `Z₄ × Z₄`, the unimodular shear has one component and distance four, while the diagonal pair `P=Q=(1,1)` has four components and distance two. Separately, embeddings of the cyclic examples into `Z₁₃ × Z₁` and `Z₁ × Z₁₈ × Z₁` reproduced the original ordered physical matrices, all ranks, dimensions and distances five and three, respectively. Across the 403 positive physically expanded cases the oracle inspected 394,334 support candidates.

## Large compact inputs and work limits

Let `m=2⁵¹¹+1`, `n=2²⁵⁵+1`, `h=2¹⁰²³+1`, and `t=2¹²⁷+1`. The rectangular cases have axis steps on the first two factors. The shear on equal factors is unimodular. The hidden factor supplies `h` copies of the rectangular component. In the 16-factor example both steps are the all-ones diagonal, giving a cyclic subgroup of order `t` and `t¹⁵` components. Its two steps agree, so the period lattice has a length-two vector and no length-one vector. All four computations disabled whole-lift, ring-matrix and ring-element packed and sparse lowering.

| Group and steps | Group order bits | Components | Distance | Producer groups | Reader groups | Replacement minors visited | Certificate bytes |
|---|---:|---:|---:|---:|---:|---:|---:|
| Zₘ × Zₙ, axes | 767 | 1 | n | 30 | 29 | 5 | 1,379 |
| Zₘ × Zₘ, (1,1) and (1,2) | 1,023 | 1 | m | 33 | 31 | 5 | 1,918 |
| Zₘ × Zₙ × Zₕ, axes | 1,790 | h | n | 40 | 39 | 9 | 2,611 |
| (Zₜ)¹⁶, diagonal | 2,033 | t¹⁵ | 2 | 172 | 303 | 152 | 2,713 |

Besides the original diagonal determinant, the reader can visit at most `2r + r(r−1)/2` replacement minors for `r` cyclic factors. Once the running gcd reaches one, the remaining minors cannot change it. In the 392-case census the reader visited 2,280 of 2,352 possible replacements, including 788 zero minors. The associated gcd calculations used 1,896 Euclidean-division groups. In the 16-factor diagonal example it visited all 152 replacements, 120 of which vanished. These counts distinguish the number of determinants from the charged arithmetic on their values.

The campaign admits up to 16 factors, 4,096-bit integers and 100,000 symbolic work groups. The physical oracle admits 24 group sites and 750,000 support candidates per sector. It permits all weights on blocks of at most 18 qubits and up to weight six on the larger physical examples. Ten controls exercise factor/width/work refusals, incorrect dimension, cross-schema and cross-source reuse, the physical search cutoff, and the single-factor physical path boundary. Raw records retain errors or incomplete intervals.

```sh
mkdir -p output
PYTHONPATH=src python scripts/benchmark_abelian_binomials.py > output/abelian-binomials.jsonl
```

The frozen source and driver at commit `9d894a3` passed all 407 positive observations and ten controls on CPython 3.12.12. Across the 392 step/origin observations, symbolic production took 22.9 ms in total and instrumented symbolic verification took 19.0 ms. Native packed lowering took 92.6 ms and the physical search and subgroup check took 43.6 ms. These are single-run call timings. The reader timer includes the diagnostic counter for replacement minors, and the physical-oracle timer excludes initial literal row construction. Each JSONL record retains its timings, measured work, limits and source identities.
