# Order-63 case study

[Documentation](../../README.md) / [Experiments](../README.md)

Among binary scalar cyclic lifts of order 63 with exactly five terms in
each seed and at least 28 logical qubits, the maximum distance is ten.
The [attaining construction](../../../examples/constructions/cyclic_126_30_10.json)
has parameters `[[126,30,10]]`. The finite optimization and the recovery
experiments answer separate questions.

[Check both ordered presentations](ordered_evidence.md) to verify the
physical rows, logical frames and individual distance bounds for this
code and A2, and compare their original and reduced checks.

[Sequential memory evidence](../memory/sequential_evidence.md) checks both
readout bases, single-fault responses and the five-round DEM budget.

## Verify the maximum

- [Portable proof](compact.md) rebuilds the population and verifies the
  maximum using only the Python standard library.
- [Construction and reproduction](optimum.md) gives the seed convention,
  physical witnesses and commands for the full computation.
- [Independent checks](optimum_validation.md) explains how the individual
  distance and the family-wide upper bound were validated.

For the underlying methods, start with the [dimension census](../../constructions/rates/README.md).
The [research note](../../../report/order_63.tex) summarizes the proof.
[Report instructions](../../../report/README.md) cover the LaTeX build.

## Compare decoding and recovery

1. [Matched baseline](decoding.md) compares the distance-ten code and A2
   on shared errors and identifies trials where the decoder stalls.
2. [Refinement protocol](branch_protocol.md) defines fresh trials and
   controls for bounded syndrome search.
3. [Held-out results](branch_results.md) separate changing the decoder
   from changing the code.
4. [Coverage pruning](coverage_decoding.md) revisits archived search
   cutoffs at the same node limit. These are selected failures.
5. [Coverage pilot](coverage_pilot.md) compares block cutoffs under packing
   and coverage on 256 fresh paired errors for the distance-ten code alone.
6. [Statistical evidence](../memory/statistical_evidence.md) checks fresh
   shared errors and a separate three-round circuit experiment.
