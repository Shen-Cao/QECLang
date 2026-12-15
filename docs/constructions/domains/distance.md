# Screening a domain for a distance target

[Documentation](../../README.md) / [Constructions](../README.md) / [Divisor domains](README.md)

A single short polynomial word can rule out a distance target on **every positive-dimensional member** of a [cyclic divisor domain](indexing.md). This check does not enumerate the support pairs, construct an index or require that the domain contain a code. Use the population check separately to establish nonemptiness.

## Reject a target before generating candidates

```sh
mkdir -p output
spec=examples/domains/a2_divisor.json
qeclang cyclic-domain bound "$spec" --target 23 > output/ceiling.json
qeclang cyclic-domain inspect-bound "$spec" output/ceiling.json --target 23
```

For this specification, the search finds a weight-22 word and rules out distance at least 23. The [published A2 member](../cyclic/distance/portfolio_validation.md) has exact distance eight. A common upper bound need not be tight on a particular member. When the bound equals or exceeds the requested target, `unresolved` means feasibility remains open. Without a target, the result reports an upper bound with no rejection.

## Realize the word on an individual code

```sh
member=examples/constructions/generalized_bicycle_a2.json
qeclang cyclic-quotient certify "$member" > output/chart.json
qeclang cyclic-domain witness "$spec" output/ceiling.json "$member" output/chart.json > output/witness.json
qeclang cyclic-quotient inspect-logical "$member" output/witness.json
qeclang cyclic-quotient program "$member" output/chart.json output/witness.json > output/program.json
qeclang run output/program.json --max-axis 0 --max-matrix-bits 0 > output/run.json
qeclang run output/program.json --max-axis 0 --max-matrix-bits 0 --inspect output/run.json
```

The materializer rechecks the bound, the exact polynomial chart and the prescribed order, weights, anchor convention and divisibility. It tries the original VV block first and uses CC if needed. The output identifies the physical sites, quotient coordinates, stabilizer multiplier and an odd-pairing operator in the opposite sector. This [translated logical certificate](../cyclic/workflows.md) stands on its own after materialization.

## What the certificate proves

Let D be the prescribed common divisor of the two Z syndrome polynomials. If both seed weights are even, both polynomials vanish at one. The effective divisor E is then the least common multiple of D and `1+x`. Otherwise E equals D. A nonzero binary word W of degree less than L is a certificate if an ordinary polynomial identity holds:

```text
E W = (x^L + 1) U
```

Both placements `(W,0)` and `(0,W)` have zero Z-error syndrome. At least one represents a nontrivial logical class. If both were stabilizers, the two coprime reduced syndrome polynomials would annihilate W. Their Bézout identity would force W to be zero. This is the classical cyclic upper bound of [Wang and Pryadko, Statements 1–2](https://arxiv.org/pdf/2203.17216#page=3) applied to a common prescribed factor. [Proof and conventions](../../../report/sections/cyclic_quotient/annihilator.tex).

An empty seed has its own singleton rule, conditional on positive logical dimension. Two nonempty seeds with E equal to one return `unavailable`. This result supplies no distance information. An impossible combination of weights and divisor can still have a valid conditional bound.

## Search and inspection costs

The first candidate is the cofactor M = (x^L + 1) / E. For binomial E, the shifts of M by less than the degree of E have disjoint supports, so no nonzero combination can reduce its weight. Otherwise, the producer first tests whether a proper translation fixes E, which gives a two-site word. It can then search multipliers of M in Gray order, changing a single shifted copy of M per step. Every nonzero word has a cyclic translate containing site zero. Since M has constant coefficient one, only odd multipliers are needed.

`--max-candidates` bounds additional Gray candidates. Zero still permits the cofactor and period checks. `--max-steps`, `--max-order` and `--max-terms` bound work and source shape. A stop after finding the first valid word can retain `bounded` evidence. The inspector checks a single identity under its own arithmetic ceiling. It neither repeats the scan nor certifies a minimum classical distance. The reported candidate count is historical. Materialization also charges chart admission, coordinate extraction, reconstruction and physical partner construction. `--max-output-sites` limits the combined supports.

The Python API is in `qeclang.analysis.divisor_bound`. Call `certify_divisor_bound`, `check_divisor_bound` and `materialize_divisor_bound` with an explicit `CyclicDivisorSpec`. See [physical validation](distance_validation.md).
