# Checking cyclic exclusions against physical supports

[Documentation](../../../README.md) / [Constructions](../../README.md) / [Cyclic quotients](../README.md) / [Distance](README.md)

The [symbolic low-weight calculation](low_weight.md) gave the correct lower endpoint on every ordered pair of binary scalar supports at orders one through six. It also excluded logicals through weight three for all six published generalized bicycle constructions in the [quotient study](../validation.md). The calculation uses a polynomial chart and translated support patterns. It never visits the logical-class orbits.

## Physical oracle

For every small source the oracle forms the X and Z rows directly from the seed exponents and closes each stabilizer span under XOR. In both sectors it visits every nonempty physical support through weight three. It tests the opposite-check parities and checks membership of every closed support in the appropriate span. For a code with logicals, the expected lower endpoint is the first weight with a logical, or four if no such word was found. The physical oracle separately reconstructs each submitted membership from the original rows and checks the upper witness for weight, zero syndrome and nonmembership.

| Order | Sources | No logicals | Exact 1 | Exact 2 | Exact 3 | Exact 4 | Open interval |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 4 | 3 | 1 | 0 | 0 | 0 | 0 |
| 2 | 16 | 12 | 3 | 1 | 0 | 0 | 0 |
| 3 | 64 | 45 | 9 | 10 | 0 | 0 | 0 |
| 4 | 256 | 192 | 15 | 49 | 0 | 0 | 0 |
| 5 | 1,024 | 765 | 33 | 76 | 150 | 0 | 0 |
| 6 | 4,096 | 2,880 | 79 | 633 | 432 | 60 | 12 |
| **Total** | **5,460** | **3,897** | **140** | **769** | **582** | **60** | **12** |

The census checked 2,852,440 physical support and sector pairs. Its receipts contained 964 explicit logical witnesses and 72 stabilizer multipliers in completed exclusion layers. All remaining finite upper bounds used the chart's second column. In the 60 distance-four cases the weight-four witness closed the interval after the weight-three exclusion. The oracle did not enumerate a fourth weight layer.

For larger orders the oracle builds the literal syndrome columns. It indexes sites by column and, for each pair of distinct sites in ascending order, finds all larger third sites whose columns equal the pair's XOR. This enumerates exactly the closed triples, including triples with zero columns. Binary elimination supplies ranks and stabilizer membership. No translation reduction is used in either physical oracle.

## Degenerate and asymmetric controls

At order six, `A={0,2,3,5}` and `B={0,1}` yield three weight-two stabilizers and 14 weight-three logicals per sector. In Z, sites 0 and 3 have identical syndromes. Their pair equals the XOR of Z rows 0, 1 and 2. This example has distance three.

At order twelve, `A={0,1,4,9}` and `B={0,1,2}` give four weight-three stabilizers per sector. The symbolic proof uses a single translated Z representative with sites 0, 4 and 8. The interval is `[4,5]`. A separate order-seven example with different X and Z chart divisors gave distance three. The order-128 repeated-root example gave `[4,56]`. A [separate orbit calculation](orbit_distance.md) already attained weight eight on that input.

## Published examples

The reference constructs both matrices directly from the published first columns and compares every ordered row with the native construction. All six cases have no nonzero closed support through weight three in either sector. The calculation below uses the canonical Z upper only. The final column lists the best weight from the [earlier eight coordinate requests](../validation.md). These distinct upper witnesses remain useful when their weights are smaller.

| Code | Qubits | Logical qubits | This interval | Structural steps, producer / reader | Receipt bytes | Earlier upper |
|---|---:|---:|---:|---:|---:|---:|
| A1 | 254 | 28 | [4,92] | 133 / 128 | 1,451 | 82 |
| A2 | 126 | 28 | [4,20] | 133 / 128 | 1,253 | 20 |
| A3 | 48 | 6 | [4,16] | 451 / 635 | 1,159 | 8 |
| A4 | 46 | 2 | [4,12] | 411 / 603 | 1,157 | 12 |
| A5 | 180 | 10 | [4,57] | 171 / 411 | 1,340 | 57 |
| A6 | 900 | 50 | [4,35] | 171 / 411 | 2,474 | 33 |

The structural counts exclude chart admission and serialization. Producer and reader count different operations. The producer matches cyclic gap strings, while the reader searches shifts incident on a fixed check and merges sorted difference lists. The receipt size includes the chart. The chart requires packed polynomials and remains subject to an order cap. A low structural count alone does not imply constant total cost.

## Reproduction

```sh
mkdir -p output
PYTHONPATH=src python scripts/benchmark_cyclic_low_weight.py > output/cyclic-low-weight.jsonl
```

The frozen campaign at `1396cab` passed 5,469 sources and 12 controls on CPython 3.12.12. It disabled physical lowering inside the symbolic calls. Every receipt was serialized and read back before verification. Controls include deleted memberships, false multipliers, a trivial alleged logical class, an incorrect weight, a foreign chart, an altered bound, and independent producer and reader limits. The summary checks source stability and counts exceptional and failed cases.
