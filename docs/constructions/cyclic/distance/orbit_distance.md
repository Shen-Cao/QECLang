# Validating code-wide distance from cyclic class orbits

[Documentation](../../../README.md) / [Constructions](../../README.md) / [Cyclic quotients](../README.md) / [Distance](README.md)

The orbit method recovers the native X and Z distances on all 340 scalar cyclic seed pairs at orders 1–4. It also resolves a seven-site lift with 63 nonzero Z classes by solving nine class minima. On a different family where every orbit has size one, the trellis made exactly as many transitions as a separate solve for each Z class. The class action determines the computational benefit. [Code-distance API and CLI](code_distance.md) · [Fixed-class minima](coset_minima.md).

## Independent physical comparison

The proof works in the Z sector. The experiment verifies that exchanging the two physical blocks and negating each cyclic site index maps every X generator to its corresponding Z generator and vice versa. It checks the actual rows, including reordered and redundant checks. On the small and comparison families it also maps every nonzero X-class representative through that permutation and recovers its destination Z label by labeled binary elimination. The resulting map is a bijection and preserves physical weight. This justifies inferring both sector distances from one sector even when X and Z use different quotient divisors.

One physical cyclic shift advances both site blocks by one. The external oracle permutes the actual qubit masks, recovers their logical coordinates from the physical check-row basis, and repeats until the label returns. It checks the least label and period of each orbit and the disjointness and cardinality of the retained union. An exact lower bound above one requires coverage of all `2^k−1` nonzero labels. A checked physical witness of weight one establishes distance one immediately. For `k=0`, both distance endpoints are empty.

For every small input the campaign enumerates all physical words in both sectors, compares the minima within the shifted classes, and obtains the independent native distance by physical support-weight search. Across orders 1–4 that examined 139,808 physical word/sector pairs. There were 252 zero-dimensional codes, 28 codes of distance one and 60 of distance two. The producer recorded 248 Z-class representatives covering 348 nonzero labels. The complete finite external partition contained 488 orbits and 948 nonzero labels. All 28 distance-one inputs stopped before complete coverage. The remaining 312 sources had complete coverage, including the empty quotient on all 252 zero-dimensional sources.

## Fixed comparison of search work

The comparator solves each nonzero Z label separately and inspects each result with the backward trellis. Both policies admit span six, at most 64 states, and two metric rows of at most 128 entries in total. Each fixed-class call is limited to 300,000 transitions, 150,000 state visits and 16,384 traceback slots. Each method has cumulative ceilings of 1,500,000 transitions, 3,000,000 state visits, 10,000,000 algebra steps, 128 solves and 4,000,000 bytes of retained coset evidence. The orbit method also allows up to 4,096 candidate labels and 32,768 cyclic shifts. Producer and reader keep independent work accounts. The separate-label baseline invokes the ordinary class API and rechecks its source chart on each call. The orbit method shares the source setup and tap layout.

For each ordinary comparison all reported nonzero class values agreed with the separate solves. The transition counts below concern Z-sector work in both columns. They exclude the external physical oracle and the X/Z isometry checks.

| Family | Sources | Z labels | Retained orbit solves | Forward transitions, orbit / individual | Reader transitions, orbit / individual |
|---|---:|---:|---:|---:|---:|
| Every orbit singleton | 10 | 30 | 30 | 418,808 / 418,808 | 390,432 / 390,432 |
| Every period three | 5 | 75 | 25 | 165,402 / 503,046 | 141,880 / 425,640 |
| Mixed periods at order 6 | 1 | 15 | 9 | 882 / 1,470 | 1,116 / 1,860 |
| Period seven with reciprocal divisors | 1 | 63 | 9 | 1,334 / 9,686 | 2,268 / 15,876 |

The frozen campaign at `c0f3c34` ran on CPython 3.12.12. Across the five period-three inputs the orbit producer took 45.75 ms and its independent reader took 48.41 ms. The separate-label producer and reader together took 310.40 ms. For the ten singleton-orbit inputs the corresponding times were 105.54 ms, 123.29 ms and 237.23 ms. These single-run timers cover the named calls. The separate-label timer also covers per-class ledger updates and counting retained payload bytes. Setup of the common chart, physical comparison oracles, and writing JSONL fall outside the comparison timers. Implementations share different amounts of intermediate work, so the timing ratio does not measure the isolated cost of a translation.

The five period-three registries retained 18,983 bytes of orbit rows, compared with 53,357 bytes of individual coset receipts with the shared chart omitted. Their complete orbit receipts occupied 26,758 bytes in canonical JSON. With singleton orbits, the counts were 22,756, 21,332 and 38,366 bytes, respectively. A retained orbit row includes its label and period as well as its compressed coset receipt.

In the original four-tap family, the chart divisor `x+1` fixes every label under a shift. All six X/Z minimum weights at each of the ten orders reproduced the earlier results. Code distance is four at orders 8–10 and five at 11–13, 31, 63, 127 and 255. Direct distinct-boundary enumeration also checks each Z class through order 13. In this family the sector isometry removes the need to search X, but rotation saves no Z-class solves. Chart and layout reuse still reduced producer algebra accounting from 20,595 to 9,733 groups over the ten sources. [Original six-class results](coset_minima.md).

For the period-three family, native A exponents are `{0,−1,−2}` modulo the order and B exponents are `{0,1,3,4}`. At all five selected orders the Z divisor is `1+x+x²`. The 15 nonzero ordered coordinate pairs split into five orbits, each of period three.

| Order | Checked X/Z distance | Orbit producer transitions | Separate Z-class producer transitions |
|---:|---:|---:|---:|
| 6 | 2 | 1,242 | 3,726 |
| 12 | 3 | 5,904 | 17,958 |
| 30 | 3 | 19,728 | 60,006 |
| 63 | 3 | 45,072 | 137,094 |
| 126 | 3 | 93,456 | 284,262 |

At order 6 the seeds `A={0,4}, B={0,1,2,3}` give divisor `(1+x)²`. The physical partition contains three singleton and six two-member orbits, and both sector distances are three. At order 7, `A={0,4,6}, B={0,2,3,4}` give distinct X/Z divisors `0xd` and `0xb`. The physical sector map permuted the 63 nonzero labels, and the nine size-seven Z orbits gave distance three in both sectors. These two examples also have independent complete physical-word distance checks.

## What survives an incomplete search

Two larger cases cap candidate scans at 32, orbit-shift steps at 512 and retained representatives at four. The span-six cap remains in force. Both obtained valid interval evidence with incomplete coverage.

| Input | k | Retained orbits | Labels covered | Nonzero labels | Trellis span | Checked code interval |
|---|---:|---:|---:|---:|---:|---|
| Published A2, 126 qubits | 28 | 4 | 252 | 268,435,455 | 41 | [1,20] |
| Order-128 repeated-root example | 32 | 4 | 64 | 4,294,967,295 | 19 | [1,8] |

The repeated-root example has `A=1+x¹⁶` and `B=(1+x¹⁶)(1+x+x³)` over the modulus `(1+x)¹²⁸`. In both cases the orbit leaves bound their classes without allocating the oversized trellises. The winning multiplier reconstructs a nontrivial logical on the original check presentation. The paper reports distance eight for A2. The partial registry here supplies a physical upper bound of 20. [A2 construction and conventions](../validation.md).

On the order-6 period-three fixture the initial upper bound is three and the exact distance is two. Scanning zero candidates or admitting one shift returns `[1,3]`. Admitting a single orbit covers three labels and improves the interval to `[1,2]`. A one-byte orbit-record allowance also retained the weight-two winner. The search spent 270 transitions, discarded its first oversized orbit row and credited zero covered labels. When all transitions were prohibited, all 15 labels received bounded orbit evidence and the interval stayed `[1,3]`. Covering every label and establishing a sufficiently strong bound in every class are separate requirements.

A reader with no transition allowance independently verified the fully solved fixture's physical upper weight of two, returned `budget_exhausted`, and retained `[1,2]` without exactness. Modified periods, a duplicate registry entry, a valid coset solve indexed by a nonminimal orbit member, a false winner weight, and an exact lower claim on a partial registry were rejected. A materialized upper witness from the one-orbit run passed the native CSS syndrome and odd-pairing checks.

With two empty seeds at order 2,048 the weight-one witness certifies distance one while leaving the nonzero-label union unenumerated. A unit seed paired with an empty seed at order 4,096 has no logical qubits. Both controls ran with zero candidate, shift, orbit and transition allowances and with physical lowering disabled.

```sh
mkdir -p output
PYTHONPATH=src python scripts/benchmark_cyclic_distance.py > output/cyclic-distance.jsonl
```

The JSONL records each source, checked coverage and intervals, physical orbit partitions within the declared oracle cap, separate-class comparisons, per-stage time and work, and all 14 explicit controls. Retained orbit-byte counts refer to the compressed rows. The chart, the separate upper witness, protocol metadata and runtime object overhead have their own costs. The fixed matched comparisons measure these particular class actions and policies.
