# Physical validation of cyclic coset minima

[Documentation](../../../README.md) / [Constructions](../../README.md) / [Cyclic quotients](../README.md) / [Distance](README.md)

On the 510-qubit short-span example, the three nonzero X classes have minimum weights 102, 103 and 5. The Z minima are 102, 5 and 103. The code distance is therefore five. Computing only the first class would give an accurate class minimum and a very loose upper bound on code distance. The campaign covers all classes on this family and validates the minimum of each specified stabilizer coset. [API and CLI example](minimize.md) · [Trellis derivation](../../../../report/sections/cyclic_coset_minimum.tex).

## Reference and budgets

For fixed sector and quotient coordinates, the physical candidate is the canonical representative plus an XOR of the original stabilizer rows. A polynomial `rho` selects these rows by index. The unique multiplier has degree below `L−deg(g)`, so its final `deg(g)` bits are fixed to zero. The trellis rotates each output block and its reference together to minimize the cyclic span of its taps. The receipt's multiplier always refers back to the original row indices.

The producer minimizes over compatible cyclic initial histories using a forward dynamic program. When it improves on the canonical representative, it recovers a multiplier by tracing a winning history. The independent reader reconstructs the corresponding physical word and checks an exact lower bound with a backward dynamic program whenever search is needed. The benchmark also reconstructs the word directly from packed stabilizer rows and checks its original syndrome and quotient coordinates.

At orders through 13, a separate oracle performs binary elimination on the physical stabilizer rows and enumerates the resulting independent basis in Gray-code order. Flipping one basis row at each step visits every distinct stabilizer once. The oracle minimizes the weight of the resulting original-site representatives and verifies that its best word belongs to the requested class. This reference has no cyclic rotation, period origin, transition table or traceback.

The producer and reader each permit maximum span six, 64 states, 128 simultaneous metric entries, 300,000 transitions, 150,000 state visits and 16,384 traceback entries per class. Chart admission has a separate 4,096-order and 10,000,000-arithmetic-step policy. The physical validation uses a separate packed budget. A single large class can exhaust a trellis budget even when the quotient certificate and its initial witness fit.

## Exhaustive small-code results

All ordered pairs of arbitrary scalar binary seeds at orders 1–4 were included. For both sectors the driver requested every valid coordinate pair. All 2,576 class minima agreed with physical enumeration and independent replay, including 680 zero classes.

| Order | Seed pairs | Sector/class requests | Physical words examined | Strict improvements over `rho=0` |
|---:|---:|---:|---:|---:|
| 1 | 4 | 14 | 20 | 0 |
| 2 | 16 | 80 | 176 | 0 |
| 3 | 64 | 434 | 1,520 | 30 |
| 4 | 256 | 2,048 | 12,032 | 170 |
| **Total** | **340** | **2,576** | **13,748** | **200** |

Among the 1,896 nonzero requests, 200 produced a strictly lighter representative. The sum of weights decreased by 556. Across the 340 constructions, 252 had no logical qubits, 28 had distance one, and 60 had distance two. Zero-class minima have weight zero and are excluded from code-distance aggregation. Empty, monomial, repeated-root and zero-rank boundary spaces are present in the census.

## Short-span family

At each order `L` the native A support consists of `0,−1,−2,−3` modulo `L` and the B support is `0,1,2,4`. The rotated generators have maximum span four. Both divisors are `x+1`, yielding two logical qubits and three nonzero coordinate pairs per sector. There is one forced zero suffix bit, leaving eight compatible starts among 16 states. All six requested minima were exact at each of the following orders.

The triples are in coordinate order `(1,0), (0,1), (1,1)`. The canonical weights are `(2L,2L−5,5)` in X and `(2L,5,2L−5)` in Z for these inputs.

| Order | X minimum weights | Z minimum weights | Code distance |
|---:|---|---|---:|
| 8 | 4, 5, 5 | 4, 5, 5 | 4 |
| 9 | 4, 5, 5 | 4, 5, 5 | 4 |
| 10 | 4, 5, 5 | 4, 5, 5 | 4 |
| 11 | 6, 5, 5 | 6, 5, 5 | 5 |
| 12 | 6, 5, 5 | 6, 5, 5 | 5 |
| 13 | 6, 7, 5 | 6, 5, 7 | 5 |
| 31 | 14, 13, 5 | 14, 5, 13 | 5 |
| 63 | 26, 27, 5 | 26, 5, 27 | 5 |
| 127 | 52, 51, 5 | 52, 5, 51 | 5 |
| 255 | 102, 103, 5 | 102, 5, 103 | 5 |

The six orders through 13 also agreed with 48,384 physical candidate checks. At orders 31–255 the upper bound was reproduced by the physical row multiplier and the lower bound by backward replay. Across all ten orders, 40 of 60 canonical class representatives became lighter. The forward computations used 837,616 transitions and the independent backward checks used 780,864. The largest per-call traceback table had 4,080 entries at order 255.

On CPython 3.12.12, the frozen source and driver at commit `41068f4` took 0.232 s for the 60 short-span producer calls and 0.267 s for the 60 independent inspections. The Gray oracle took 0.004 s on its subset of 36 classes through order 13. Across all 2,576 small-census classes, production took 0.278 s, inspection 0.301 s, and Gray enumeration 0.015 s. These are single-run timings of the named stages and exclude per-source chart and physical-matrix setup, independent reconstruction after the calls, and JSON emission.

The family has a direct weight-five upper bound for every `L≥5`. In the Z-sector chart, dividing the two syndrome generators by `x+1` gives `s'=1+x²` and `t'=1+x²+x³`. The nonzero class `(0,1)` therefore has canonical physical support `{0,2,3,L,L+2}`. The table establishes a matching lower bound only at the listed orders where all nonzero classes have minimum at least five.

An additional order-12 fixture shifts the A support by five and the B support by three. The physical map fixes VV indices and shifts CC indices by minus eight modulo 12. It maps both entire generator multisets to the translated presentation. All six physical class minima were preserved. The X coordinate pairs `(0,1)` and `(1,1)` exchange under that map. The comparison identifies each destination class by its translated physical representative.

## Refusals and independently attainable weights

The same span-six policy was applied to three specified nonzero coordinate pairs in each sector of the published A2 and A3 examples. Their required spans were 41 and 15. All 12 requests retained the canonical upper witness and the trivial nonzero lower bound. Taking the smallest inspected upper gives `[1,20]` for A2 and `[1,8]` for A3. The paper reports distance eight for both. This campaign establishes neither minimum on those published inputs. [Construction and first-column conventions](../validation.md) · [Panteleev and Kalachev, Appendix B](https://arxiv.org/pdf/1904.02703#page=20).

At order 31 the Z class `(1,0)` goes from weight 62 to 14. The multiplier `0x2108421` attains the weight-14 word on the original physical sites. Its explicit opposite-sector witness passed native CSS syndrome and odd-intersection checking. The following cases distinguish the cost of reaching an optimum from the cost of certifying it:

* With zero transitions, zero state visits or too little room for two metric rows, the producer retained `[1,62]`.
* With zero traceback capacity the forward pass completed all eight starting histories, using 7,024 transitions. It retained `[1,62]` with multiplier zero because it lacked the recovered improved word.
* A reader allowed zero transitions on the full optimum receipt verified the improved multiplier and retained `[1,14]` under `budget_exhausted`. Its exact minimum field remained empty.
* The reader rejected an attainable weight-62 word falsely labeled optimal, a multiplier altered by the annihilator `F` that gives the same physical rows but violates the canonical degree limit, and a changed rotation origin. The zero class required no transitions.

```sh
mkdir -p output
PYTHONPATH=src python scripts/benchmark_cyclic_cosets.py > output/cyclic-cosets.jsonl
```

The JSONL includes the source-bound chart, canonical representative weight, attained word, forward receipt, backward inspection, physical oracle where applicable, limits, work and per-stage times. It retains bounded cases and errors. A successful summary verifies the planned class counts, 11 controls and stable source hashes. A partial sample of nonzero classes yields only the reported code-distance bounds.
