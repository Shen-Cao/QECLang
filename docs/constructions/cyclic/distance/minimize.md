# Minimum weight within a cyclic logical class

[Documentation](../../../README.md) / [Constructions](../../README.md) / [Cyclic quotients](../README.md) / [Distance](README.md)

`cyclic-quotient minimize` searches the stabilizer translates of one specified X or Z logical. The source, sector and two quotient coordinates identify the class. On the 62-qubit example below, the canonical Z representative of `[0x1,0x0]` weighs 62. The least attainable weight in that class is 14. [Construction input](../../../../examples/constructions/short_span_31.json) · [Polynomial logical coordinates](../coordinates.md).

```sh
mkdir -p output
qeclang cyclic-quotient certify examples/constructions/short_span_31.json \
  --format certificate > output/span31-chart.json
qeclang cyclic-quotient minimize examples/constructions/short_span_31.json \
  output/span31-chart.json --sector z --coordinates 0x1 0x0 > output/span31-minimum.json
qeclang cyclic-quotient inspect-minimum examples/constructions/short_span_31.json output/span31-minimum.json
qeclang cyclic-quotient materialize examples/constructions/short_span_31.json \
  output/span31-minimum.json > output/span31-physical.json
qeclang cyclic-quotient inspect-logical examples/constructions/short_span_31.json output/span31-physical.json
```

The minimum receipt carries a polynomial boundary multiplier. Adding the original stabilizer rows selected by its set bits to the canonical representative produces the attained physical word. The independent reader reconstructs that word and checks its weight on the source. For an exact claim it also checks the lower bound, using a backward dynamic program when search is required. Materialization emits the physical operator and an opposite-sector logical with odd overlap. This witnesses the attained weight and class. The separate minimum receipt carries the optimality evidence.

## When the trellis helps

The two blocks are periodic binary convolutions of the same stabilizer multiplier. A rotation of each output block can put its taps in a shorter interval. At each position, the next input bit and a finite history of preceding bits determine the two output bits and their combined Hamming cost. The final history must equal the starting history. For a sector divisor of degree `d`, the canonical multiplier has degree less than `L−d`, which fixes the last `d` inputs to zero and reduces the possible starting histories.

The example has 30 independent stabilizer rows, so direct boundary enumeration has over one billion distinct physical words in the class. The longest rotated tap span is four. Its trellis has 16 states and eight permitted starts. Longer spans increase memory and work exponentially. The two rotations govern evaluation order only. The returned boundary multiplier and physical sites refer to the original construction.

## Reading partial results

`--max-span`, `--max-states` and `--max-metric-entries` bound trellis admission. `--max-transitions` and `--max-state-visits` bound the recurrence. `--max-traceback-entries` limits the storage needed to recover a winning path; the backward verifier computes costs without storing predecessors. The quotient analysis has separate polynomial and physical-output limits.

If an exact search cannot finish after the class and an upper witness have been admitted, the receipt can retain a bounded interval and a feasible multiplier. A nonzero class has lower bound one before stronger evidence. `minimize` returns exit code 2 for a bounded result. `inspect-minimum` can check an honestly bounded receipt. If its own budget prevents verification of an exact lower conclusion, inspect its `status` and `attainable` fields for the independently established result.

An exact nonzero-class minimum upper-bounds the code distance. The identity class has minimum zero. The code-wide command combines information across nonzero classes and checks the coverage. [Class coverage and code-wide distance](code_distance.md) · [Trellis derivation](../../../../report/sections/cyclic_coset_minimum.tex) · [Physical controls and measurements](coset_minima.md).
