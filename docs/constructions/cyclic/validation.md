# Physical validation of cyclic quotient coordinates

[Documentation](../../README.md) / [Constructions](../README.md) / [Cyclic quotients](README.md)

For all 340 ordered pairs of binary scalar seeds at cyclic orders 1–4, the sector charts agreed with literal CSS rows, binary rank, stabilizer membership and physical reconstruction on every one-sector input. This includes zero seeds, monomials, codes with no logical qubits, and rings with repeated factors. All 1,896 nonzero coordinate requests in this census produced a syndrome-free physical operator and an opposite-sector partner with odd overlap. [Coordinate API and CLI](coordinates.md) · [Derivation](../../../report/sections/cyclic_quotient.tex).

## Independent physical comparison

For each order, the driver tries every bit mask for A and every bit mask for B. In each sector it tries every physical word on the two blocks. The identity is counted once per sector. Raw X and Z syndromes are checked in the original row order. For a closed residual the question includes the ordered coefficients of both quotient polynomials, in addition to the distinction between logical and stabilizer.

The physical oracle builds a binary lookup basis for those coefficients. It materializes the declared unit-coordinate representatives using translations and XOR of physical bit masks. It inserts the original same-sector check rows into a binary echelon basis with zero labels, then inserts each unit-coordinate representative with its own single-bit label. Any dependence among the added labels, nonzero opposite syndrome, or failure to span the entire physical kernel is an error. Reducing a physical word in this basis recovers its two coefficient masks without applying the residual producer's polynomial division algorithm.

For each closed residual, native packed row-space membership must identify the same zero class, and the difference from its canonical representative must be in the stabilizer span. The polynomial multiplier is checked as an **explicit XOR of original generator rows**, reconstructing the input exactly. For synthesis, the independently assembled representative must match the returned physical support. The native CSS witness verifier checks a nonzero representative and its proposed dual. A zero-coordinate request gives the empty representative.

| Order | Ordered seed pairs | Detectable words | Stabilizers | Nontrivial logicals | Nonzero coordinate syntheses |
|---:|---:|---:|---:|---:|---:|
| 1 | 4 | 12 | 14 | 6 | 6 |
| 2 | 16 | 336 | 110 | 66 | 48 |
| 3 | 64 | 6,672 | 854 | 666 | 306 |
| 4 | 256 | 119,040 | 7,022 | 5,010 | 1,536 |
| **Total** | **340** | **126,060** | **8,000** | **5,748** | **1,896** |

The census covers 139,808 physical word/sector observations and 2,576 synthesis requests including the 680 zero classes. Chart production cost 19–175 arithmetic groups per source and independent chart checking cost 35–93. Canonical chart certificates occupied 511–513 JSON bytes. These are operation and encoding counts for this corpus.

At order seven, native A and B words `0x51` and `0x0b` give X divisor `0xd` and Z divisor `0xb`. Both have degree three, giving six logical qubits, but they encode different polynomials. All 32,768 one-sector words agreed with the physical oracle, including 2,016 logicals and 32 stabilizers. All 128 coordinate requests agreed as well. A mixed X/Z control applied a Y correction and retained nonzero coordinates in both sectors.

## Published generalized bicycle inputs

The six A codes in Appendix B of Panteleev and Kalachev specify the positive polynomial exponents of the **first column** of each circulant. To reproduce their ordered `Hx=[A|B]` and `Hz=[Bᵀ|Aᵀ]`, the first native seed uses the negatives of the published A exponents modulo the order and the second native seed uses the published B exponents unchanged. A separate first-column constructor reads each literal entry as a function of row minus column and compares every ordered row in both sectors. [Panteleev and Kalachev, Appendix B, p. 20](https://arxiv.org/pdf/1904.02703#page=20).

| Published code | Order | Physical qubits | X/Z ranks | Checked k | Paper's reported distance or interval | Lightest witness found here |
|---|---:|---:|---:|---:|---:|---:|
| A1 | 127 | 254 | 113 / 113 | 28 | [14,20] | 82 |
| A2 | 63 | 126 | 49 / 49 | 28 | 8 | 20 |
| A3 | 24 | 48 | 21 / 21 | 6 | 8 | 8 |
| A4 | 23 | 46 | 22 / 22 | 2 | 9 | 12 |
| A5 | 90 | 180 | 85 / 85 | 10 | [15,18] | 57 |
| A6 | 450 | 900 | 425 / 425 | 50 | 15 | 33 |

For each sector let `m=deg(g)`. The four requested quotient pairs are `(1,0)`, `(0,1)`, `(x^(m−1),1)`, and the same all-ones degree-below-`m` word in both coordinates. For `m=1` the last two requests coincide. The final column is the smallest physical weight among the checked operators and partners from precisely these requests. These weights establish upper bounds. For the six published inputs, the physically checked intervals from this experiment alone are `[1,82]`, `[1,20]`, `[1,8]`, `[1,12]`, `[1,57]`, and `[1,33]` respectively. The lower endpoint uses only the nonzero physical weight of a logical. The campaign does not exclude intermediate weights in these cases.

For A3 the X logical for `(1,0)` occupies sites 2, 5, 8, 11, 14, 17, 20 and 23. The returned opposite-sector word has weight 14 and odd overlap with this operator. This checks the upper endpoint eight independently of the paper's lower-bound calculation. For A2, changing the sector to Z and using `(0,1)` produces the weight-20 witness. The native portable witness can be inspected against the supplied A2 construction. [A2 manifest](../../../examples/constructions/generalized_bicycle_a2.json).

The generic polynomial rank backend and direct packed elimination both reproduced all six dimensions. The dedicated chart returns additional coordinate maps and supports physical reconstruction and synthesis. Its production/checking groups and the generic polynomial backend's rank groups are recorded separately.

| Code | Chart producer groups | Chart reader groups | Generic dimension groups | Chart bytes |
|---|---:|---:|---:|---:|
| A1 | 6,541 | 1,251 | 2,886 | 854 |
| A2 | 1,700 | 571 | 1,117 | 659 |
| A3 | 611 | 286 | 320 | 567 |
| A4 | 639 | 269 | 252 | 565 |
| A5 | 2,591 | 968 | 1,016 | 746 |
| A6 | 46,785 | 5,136 | 21,105 | 1,877 |

At commit `1c748f6` on CPython 3.12.12, summed over the six published inputs, dedicated chart production took 30.2 ms and chart checking took 4.4 ms. The generic polynomial dimension calculation took 16.8 ms. Native lowering, literal row construction and comparison, and both packed ranks together took 41.3 ms. These calls compute different artifacts, so their times describe the cost of obtaining the stated results on these inputs.

Across the 139,808 order-1–4 trials, the one-shot residual calls charged 12,946,272 producer groups and 13,358,478 reader groups, taking 14.118 s and 13.140 s respectively. The separate physical word, coordinate and row-reconstruction comparisons took 0.754 s. These single-run stage timers exclude JSONL emission. The 2,576 synthesis requests had separate producer and reader timers and consumed 208,592 and 206,564 groups respectively.

## Larger repeated root, refusals and reproduction

At `L=4096` the native seeds are `A=1+x¹⁶` and `B=(1+x¹⁶)(1+x+x³)`. The modulus is `(1+x)⁴⁰⁹⁶`. Both divisors are `1+x¹⁶`, giving ranks 4,080 and `k=32`. An eight-site X-check input had zero class. Applying the reported row multiplier to its two original block patterns reconstructed all eight sites. The X request `(1,0)` returned a checked weight-256 operator and weight-258 conjugate. This entire case disabled packed and sparse physical lowering. The polynomial representation still uses storage proportional to the order.

The structural protocol allows cyclic order at most 4,096, 100,000 seed terms, 10,000,000 arithmetic steps per call, and 100,000 input and output site entries. The packed benchmarks separately allow an axis of 900 and a 1,100,000-bit matrix/validation payload. The generic polynomial-rank comparison admits degree up to 512 and 10,000,000 steps. The order-4,096 case uses only the quotient API. Oversized order, term, arithmetic, cancelled-input and output requests returned their resource refusals. The negative controls include a false dimension, an alternative unnormalized Bézout pair, an out-of-range coordinate, a changed stabilizer multiplier, an altered residual coordinate, and a proposed dual with even overlap. A chart that fixes the wrong coordinate convention could still classify a word as logical; these controls check the actual coefficient and physical witness claims.

```sh
mkdir -p output
PYTHONPATH=src python scripts/benchmark_cyclic_quotient.py > output/cyclic-quotient.jsonl
```

The driver checks every small observation. JSONL stores counts, work, stage timings, example receipts, a digest of the ordered observations, and the complete published witness samples. It also retains the first failing input and reason for a failed source. Artifact hashes and Python provenance accompany the records. Distances on the general cyclic domain require additional weight-sensitive analysis.
