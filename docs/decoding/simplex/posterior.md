# When the lightest correction loses

[Documentation](../../README.md) / [Decoding](../README.md) / [Simplex–repetition](README.md)

Consider independent Z flips with probability 1/4, perfect measurements
and the 29-site [simplex–repetition product](gap.md) with
m = b = 3. Suppose X checks 0, 2, 4 and 6 are violated. The unique
lightest correction occupies sites 2, 6 and 10. A correction on
**15, 21, 22 and 23** has one extra site but belongs to a more
probable logical class.

| Decision | Class | Minimum weight in class | Words at class minimum | Conditional success |
|---|---:|---:|---:|---:|
| Lightest word | 5 | 3 | 1 | 18.2362% |
| Maximum posterior mass | 0 | 4 | 7 | 21.4534% |

Both corrections produce the observed syndrome. Each succeeds whenever
the actual error differs from it by a Z stabilizer. Under the specified
channel, success therefore depends on the sum of probabilities of all
words in a class. See [Iyer and Poulin](https://arxiv.org/abs/1310.3235)
for the role of degeneracy in decoding and
[Krishnamoorthy et al.](https://arxiv.org/abs/2608.25545) for related
work on certified class comparisons. This example makes no priority claim.

## Reproduce the decision

```sh
mkdir -p output
printf '%s\n' '[0,2,4,6]' > output/reversal.json
qeclang simplex-gap decode --m 3 --length 3 --method trellis output/reversal.json
qeclang simplex-gap posterior --m 3 --length 3 --numerator 1 --denominator 4 output/reversal.json
```

```python
from fractions import Fraction
from qeclang.decoding.simplex import decode_simplex_posterior

result = decode_simplex_posterior(3, [0, 2, 4, 6], 3, numerator=1, denominator=4)
assert result["minimum_labels"] == [5]
assert result["map_labels"] == [0]
assert result["strict_reversal"]
assert Fraction(*result["map_success"]) == Fraction(126927, 591640)
```

At p = 1/10 the same syndrome favors class 5. At p = 1/2 every
logical class has equal mass. An [exact crossover calculation](crossing.md)
locates the single change between these probabilities.
The decoder takes a rational probability
in [0,1] and reduces it before computation. It models only Z flips.
Correlated X and Z components, faulty measurements and other noise
priors require different probability transitions.

## Reading the result

For p = a/d, a physical word of weight w on N sites contributes
`a**w * (d-a)**(N-w)` to its class. The joint probabilities have
common denominator dᴺ. No floating-point arithmetic enters the decision.

* `masses` lists these sums by zero-based logical label. Their sum
  `normalizer` is the numerator of the probability of the observed
  syndrome. Divide each mass by this sum for the posterior distribution.
* `class_minima` and `class_minimizers` give the least weight and the
  number of words realizing it in each class. They include feasible
  words of zero probability. `minimum_labels` contains every class with
  a globally lightest word.
* `map_labels` contains all classes of maximum posterior probability.
  Among them the decoder prefers a class with the smallest minimum
  weight and then the smallest label. It returns a checked lightest
  word of that class.
* `map_success` and `best_minimum_success` are exact rational pairs.
  The latter gives the best success probability achievable by any
  tie rule restricted to minimum-weight corrections. A strict reversal
  means the two label sets are disjoint.
* At an impossible observation the conditional probability is undefined.
  The result reports `impossible_observation`, no chosen correction and
  null conditional scores.

## Computation

The [integer transfer](../../../src/qeclang/decoding/simplex/posterior.py)
extends the [minimum trellis](trellis.md) with one state per
logical label at every edge mask. For a VV site, multiply the skipped
mass by d − a and the selected mass by a, then add. Charge every
interior edge mask according to its weight. Unlike minimum tracking,
this sum retains all paths. The final zero outgoing mask selects the
physical syndrome. The label records the VV parity at each power-of-two
simplex coordinate summed across slices.

With n = 2^m − 1 seed sites, the state count is 2^n. The
`--max-states` and `--max-work` caps apply before table allocation.
Two layers each store class masses, minimum weights, multiplicities
and representative paths under `--max-bits`. `--max-mass-bits` bounds
both the conservative probability width
`N*(d-1).bit_length()+1` and the count width nb + 1.
The site and integer payload limits exclude Python object overhead
and arithmetic scratch space. The default state budget admits m = 4
and refuses m = 5.

## Exact finite validation

```sh
PYTHONPATH=src:scripts python -m simplex_gap.posterior_benchmark > output/posterior.jsonl
```

The [benchmark](../../../scripts/simplex_gap/posterior_benchmark.py) at
`96dc82e` checked the reversal by enumerating every Z-stabilizer
translate in each of the eight classes. This [independent enumeration](../../../scripts/simplex_gap/posterior_oracle.py)
visited 131,072 words. Class 0 has mass 17,069,126,713,344 and class
5 has mass 14,509,366,050,816. The normalizer is 79,563,671,470,080.

An [independent convolution](../../../scripts/simplex_gap/posterior_table.py)
on physical site columns computed all joint masses and minimum weights
for all 4,096 syndromes. Each matched the separate conditional trellis
evaluation. The following table gives rounded unconditional success
rates obtained by summing over syndromes with their exact probabilities.
There is no sampling uncertainty in these finite sums.

| Z-flip p | Strict reversals | Best minimum rule | MAP | Gain (pp) |
|---:|---:|---:|---:|---:|
| 1/10 | 6 | 66.699998% | 66.700286% | 0.000288 |
| 1/5 | 217 | 29.521347% | 29.608629% | 0.087282 |
| 1/4 | 295 | 20.757466% | 20.921211% | 0.163744 |

The 197-site first-slice example has 15 distinct classes tied at
weight seven. Its largest mass occurred at label 13 for p = 1/8
and 1/4 and at label 9 for p = 3/8. These three single-observation
calculations used 32,768 states and about 1.3–1.5 process CPU seconds
each. The 197-site case has no exhaustive physical oracle here.
