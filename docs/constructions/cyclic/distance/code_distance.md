# Code-wide distance from cyclic logical classes

[Documentation](../../../README.md) / [Constructions](../../README.md) / [Cyclic quotients](../README.md) / [Distance](README.md)

`cyclic-quotient distance` combines fixed-class minima into a code-distance interval. It works in the Z sector of a scalar binary cyclic construction. Swapping the two blocks and reversing each block's cyclic indices maps Z logicals to X logicals with the same physical weight. This makes either sector sufficient for the full Pauli distance. [Proof and physical conventions](../../../../report/sections/cyclic_quotient/orbit_distance.tex).

## A 30-qubit example

```sh
mkdir -p output
qeclang cyclic-quotient certify examples/constructions/shift_orbits_15.json \
  --format certificate > output/orbit15-chart.json
qeclang cyclic-quotient distance examples/constructions/shift_orbits_15.json \
  output/orbit15-chart.json > output/orbit15-distance.json
qeclang cyclic-quotient inspect-distance examples/constructions/shift_orbits_15.json output/orbit15-distance.json
qeclang cyclic-quotient distance-witness examples/constructions/shift_orbits_15.json \
  output/orbit15-distance.json > output/orbit15-witness.json
qeclang cyclic-quotient inspect-logical examples/constructions/shift_orbits_15.json output/orbit15-witness.json
```

This construction encodes four qubits. The 15 nonzero Z classes fall into five translation orbits of size three. The minimum weight over those orbits is three. The winning witness can also be passed to `cyclic-quotient native` to check it against the expanded ordered rows or export it to a native workflow. [Example construction](../../../../examples/constructions/shift_orbits_15.json).

## Coverage and bounds

The two coordinates of each logical class are reduced modulo the Z-sector divisor `g`. A physical cyclic shift multiplies both coordinates by `x` modulo `g`. The reader checks the smallest representative of each retained orbit and the first positive shift that returns to it. Every label in the orbit has the same class minimum. Adding the periods of disjoint orbits gives the number of covered labels. The total is `2^k−1` for a positive-dimensional code.

With complete coverage, the least verified orbit lower bound is a lower bound for the code. Any attained nonzero logical supplies an upper bound. Uncovered classes retain the universal lower bound one. A physical upper witness of weight one can therefore prove distance one before all orbits have been visited. A code with zero logical qubits reports `no_logicals` and has no finite distance to optimize.

A bounded receipt can retain the initial nonzero witness even when no orbit search fits. It can also retain results from completed orbits. `distance` exits with status 2 on a bounded result. `inspect-distance` uses its own work limits. Its verdict distinguishes verified exactness, the number of verified labels, and an attainable upper weight. `distance-witness` materializes the physical upper witness; validating the lower bound requires the code-distance inspection.

`--max-candidates`, `--max-orbit-steps` and `--max-orbits` control class discovery or verification. `--max-algebra-steps`, `--max-total-transitions` and `--max-total-state-visits` cap shared work. The [per-class trellis controls](minimize.md) also apply. `--max-record-bytes` limits retained orbit evidence. Large logical dimension or a wide tap window can leave the interval open. [Physical comparisons and resource controls](orbit_distance.md).
