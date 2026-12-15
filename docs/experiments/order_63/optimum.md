# A weight-ten [[126,30,10]] generalized bicycle code

[Documentation](../../README.md) / [Experiments](../README.md) / [Order 63](README.md)

The maximum Pauli distance is **ten** among binary scalar cyclic lifts of order 63 with exactly five distinct terms in each seed and at least 28 logical qubits. This finite result covers 125,102,880 ordered support pairs. All 142,884 maximizing pairs encode 30 logical qubits and belong to one orbit under a common unit substitution and independent translations.

The [four-page research note](../../../report/order_63.tex) gives the argument. To verify the maximum and all its attaining presentations with just the Python standard library, use the [portable proof](compact.md). The [validation record](optimum_validation.md) describes the full calculation and the remaining limitations.

## Construct the code

The [native manifest](../../../examples/constructions/cyclic_126_30_10.json) has supports

```text
A = {0, 33, 35, 57, 62}
B = {0,  3, 15, 23, 50}
```

Use residues modulo 63 inside each of two blocks, with physical sites numbered from zero. X row r has first-block support r + A and second-block support r − B. Z row r has r + B and r − A. The second block starts at physical site 63. With first columns instead of row offsets, the two X blocks have supports `{0,1,6,28,30}` and `{0,3,15,23,50}`.

Both check matrices have rank 48. Every check has weight ten and every data qubit meets five checks of each type. A weight-ten Z logical occupies sites `{0,5,11,32,33,34,88,93,101,108}`. The X word with bit mask `0x18b6518557419` is closed and overlaps it on sites 0, 32 and 34. Odd pairing certifies nontriviality. The [independent exclusion](../../../scripts/rate_optimum/check_126.py) verifies both sector distances from the literal inputs.

The [matched decoder study](decoding.md) separately measures block recovery
on this presentation and on A2 under the same physical errors.

```sh
mkdir -p output
member=examples/constructions/cyclic_126_30_10.json
qeclang cyclic-portfolio run "$member" > output/individual.json
qeclang cyclic-portfolio inspect "$member" output/individual.json
python -I -S scripts/rate_optimum/check_126.py
```

The last command uses only the Python standard library. It checks the ranks, two logical witnesses, both exclusions through weight nine and the orbit size. It needs neither a QECLang installation nor an input file. The single code alone establishes a lower bound on the best distance in the specified family.

## Reproduce the family maximum

From the repository root, use a fresh directory for each complete run. The driver writes canonical intermediate proofs, the combined proof and the attaining manifest there. Generated files are ignored by Git.

```sh
mkdir -p output
run=output/rate-optimum
PYTHONPATH=src python scripts/benchmark_rate_optimum.py --output-dir "$run" > output/rate-optimum.jsonl
qeclang cyclic-rate inspect-optimum examples/rates/order_63.json "$run/optimum.json" --target 9
python -I -S scripts/rate_optimum/independent_upper.py "$run/optimum.json"
```

The joined verifier recomputes the spectrum of logical dimensions, checks all unit substitutions and affine images, and verifies the submitted representative proofs. The last command separately regenerates the eligible pairs and checks upper witnesses without trusting the saved population counts, image maps, distance reports or membership ranks. It accepts either the proof file or the generated directory.

The [rate specification](../../../examples/rates/order_63.json) uses a target of at least nine **in the experiment** to decide which domains need further work. The maximum follows by intersecting inequalities, independent of why those groups were selected. To recompose the saved proofs without running any search, use

```sh
qeclang cyclic-rate combine examples/rates/order_63.json "$run/screen.json" \
  "$run"/coverage-0x*.json > output/recombined.json
qeclang cyclic-rate inspect-optimum examples/rates/order_63.json output/recombined.json
```

## Interpreting the result

- `maximum` is present as an integer only for `optimal` evidence. With an open interval, the lower and upper endpoints remain available. A population with no eligible positive-dimensional members is `empty`.
- `verdict` concerns the screen's target. It is `attained` when the lower bound reaches that target and `ruled_out` when the upper bound excludes it. Neither conclusion alone proves optimality.
- `dimension_bounds` reports the maximum interval separately at each eligible k. The calculation proves eight at k = 28 and ten at k = 30. Some higher-dimensional cases still have open intervals.
- `remaining_pairs` counts positions whose exact gcd class has a ceiling at least the target. It is an upper bound on the number actually reaching the target. The separate `attaining_pairs` and `attaining_anchored_pairs` counts concern the verified maximum. The checker withholds them when the required disjoint counting argument is unavailable.
- `best_group` identifies the unit group of the retained witness. `best_index` refers to the anchored domain in the chosen evidence, which can be any domain in that group.

## Composing other proofs

The Python API is `qeclang.experiments.rate_optimum`. Call `certify_rate_optimum(spec, screen, evidence)` followed by `check_rate_optimum(spec, receipt)`. A [rate screen](../../constructions/rates/screen.md) is required. Supply at most one [complete or partial coverage receipt](../../constructions/domains/coverage.md) or [bare member optimum proof](../../constructions/domains/optimum.md) per group. Evidence must be on an anchored minimal divisor domain from the verified screen. A valid unit bijection transports bounds to the other domains in its group. Every exact common gcd class uses the tightest applicable upper endpoint. Missing evidence leaves the screened bound in place. A lower witness on one member cannot impose an upper bound on neighboring members.

`RateOptimumLimits` provides an independent screen policy and cumulative coverage allowances. The reader charges the number of mapped positions, groups, assessments, affine and ranking steps, chart and common-word work, and workflow resources across all additional domain inputs. The screen and final class accounting use separate ceilings. Shape caps still apply per source. The default wire budget is 128,000,000 bytes with at most 64 domain proofs. CLI files also have individual and aggregate input caps. A quota failure or malformed premise releases no combined scientific claim.
