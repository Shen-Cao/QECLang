# Selected finite results

[Documentation](../README.md) / [Project](README.md)

Each link leads to the construction, proof method or experiment behind the
numbers. Distances refer to a fixed presentation or a specified finite
population. Recovery statistics depend on a decoder and a noise model.

## How far can physical distance checks go?

- [Steane and the 32-qubit toric code](../workflows/distance.md) have
  distances three and four. A physical witness and a separate exclusion
  meet in each sector. [Half-support exclusions](../analysis/distance/half_support.md)
  extend this argument to distances five and six at 50 and 72 sites.
- The [qldpc 0.5.0 comparison](../analysis/catalog/qldpc_050.md) checks 14
  presentations and four constructor relations. The rectangular product
  has X distance three and Z distance two.
- The [published bicycle audit](../analysis/distance/published_bicycle.md)
  recovers distance six at 72 sites. [Syndrome branching](../analysis/distance/syndrome_branch.md)
  verifies distances ten, twelve and eighteen at 90, 144 and 288 sites
  respectively.
- A [checked distance interval](../workflows/archive/distance.md) survives
  a verified physical permutation or change of check generators. Finding
  the map and checking its action both cost work. In a [39-trial audit](../experiments/search/audit.md),
  28 seed descriptions fell into [seven affine orbits](../analysis/catalog/cyclic_affine.md).
  Reuse saved exclusion work but direct assessment finished sooner.

## What does the construction reveal?

For two binomials, a [period lattice](../constructions/binomial/distance.md)
gives both distances. Binary checks agree on all 1,596 ordered pairs at
orders two through eight. At order 102 a [shortest logical](../constructions/binomial/logicals.md)
has weight three but its lightest conjugate has weight 51. The
[product-group construction](../constructions/binomial/abelian.md) recovers
the rectangular `[[48,2,4]]` torus. Its [physical paths](../constructions/binomial/product_logicals.md)
also let an independent reader classify [residuals](../constructions/binomial/residuals.md)
and [check batches](../constructions/binomial/prepared_residuals.md).

For arbitrary scalar cyclic seeds, [quotient coordinates](../constructions/cyclic/coordinates.md)
recover the logical dimensions of A1–A6. A [fixed class](../constructions/cyclic/distance/coset_minima.md)
can have minimum weight 102 while another class contains a weight-five
logical. [Orbit coverage](../constructions/cyclic/distance/code_distance.md)
establishes distance three on 30 sites, and [component reduction](../constructions/cyclic/direct_sum.md)
carries it to four copies on 120 sites. [Symbolic exclusions](../constructions/cyclic/distance/low_weight_validation.md)
give a lower bound of four on A1–A6. The [combined portfolio](../constructions/cyclic/distance/portfolio_validation.md)
closes four distances, including `[[900,50,15]]`. The physical comparison
arm reaches the same intervals, sometimes with less work.

A [divisor constraint](../constructions/domains/validation.md) can force
high rate and also force distance two. Through order six,
[common upper bounds](../constructions/domains/distance_validation.md)
rule out distance four or higher in 288 of 388 small domains with
positive-dimensional members. In the [order-seven example](../constructions/domains/distance_validation.md#an-order-seven-incompleteness-example)
with anchored seeds of weight two or three, numerical bounds leave four
eligible domains open and a fifth has no bound. At weights (3,3) with
divisor `0xb`, the public bound is four even though all nine presentations
have k = 6 and distance two.

## What can a search establish?

- In the [order-13 study](../experiments/search/checked.md), a challenger
  with distance five tied the incumbent on its certified lower bound.
  [Refinement](../experiments/search/refinement.md) separated its interval
  `[5,6]` from four. Using that decision changed the search trajectory.
  Eleven [held-out comparisons](../experiments/search/feedback.md) on
  orders 17 and 19 left the chosen parents unchanged.
- Across [four mutation streams](../experiments/search/portfolio_validation.md),
  automatic selection beat each comparison policy once and tied it three
  times on reassessed distance. Every winner encoded two logical qubits.
  A separate half-support check verified `[[54,2,9]]`.
- Two [48-site optima](../constructions/domains/optimum_validation.md)
  at distance eight have [different stabilizer support invariants](../analysis/catalog/stabilizer_support.md).
  In the [anchored A2 domain](../constructions/domains/coverage_validation.md),
  12 representative checks cover 900 positions. Exactly 150 attain eight.

## What is optimal at order 63?

For binary scalar cyclic lifts with five terms per seed and at least 28
logical qubits, the [dimension census](../constructions/rates/validation.md)
finds 788,000 anchored pairs. The [screen](../constructions/rates/screen.md)
reduces 38 overlapping divisor domains to nine representative calculations.
Two common bounds and seven affine covers give the [maximum distance of ten](../experiments/order_63/optimum.md)
over 125,102,880 ordered pairs. A single affine orbit attains it at
`k = 30`. At exactly `k = 28` the maximum is eight. The
[portable proof](../experiments/order_63/compact.md) reconstructs the
population and checks the upper bound and an attaining code.
The [ordered evidence](../experiments/order_63/ordered_evidence.md) checks
the individual distances, logical frames and generator weights of the
attaining code and A2. [Sequential circuit checks](../experiments/memory/sequential_evidence.md)
connect these presentations to their memory boundaries and detector models.
[Static layout checks](../experiments/memory/static_layouts.md) follow the same
ordered measurements through neighbouring SWAP gates on a synthetic grid.
[Zoned layout checks](../experiments/memory/zoned_layouts.md) verify trap
transfers and reuse the signed parity checks for a neutral-atom scenario.
The [platform comparison](../experiments/memory/platform_comparison.md)
recounts all 48 order-63 routes in synthetic slots and checks the full
ideal Steane readout distribution on both architectures.
The [logical port checks](../experiments/logical/ports.md) verify an ideal
Steane encoder on arbitrary logical inputs and track signed H, S and CX
actions through a two-block sequence. The [joint Z measurement](../experiments/logical/measurement.md)
leaves one logical qubit. Signed projection and exact amplitudes agree
on both outcomes for eleven ideal inputs, including impossible branches.
For input `++`, [one logical T](../experiments/logical/magic_supply.md)
finishes by slot 168 with probability 57/64 under the specified synthetic
two-attempt supply model, counting all requests.

The [joint X measurement](../experiments/logical/four_site_measurement.md)
on two four-site blocks leaves three logical qubits. Signed projection
and exact amplitudes agree on all 504 reachable branches across 256 inputs.

## Does a stronger distance or correction guarantee improve recovery?

In the [BB72 presentation comparison](../experiments/memory/paired.md),
81 of 1,000 shared errors at 5% depolarizing noise had discordant recoveries.
The sign of the failure-rate difference remained open. Likewise all four
[matched 126-qubit intervals](../experiments/order_63/decoding.md) included
zero. [Held-out refinement](../experiments/order_63/branch_results.md)
lowered block failures for both codes at both tested noise levels. The
between-code comparison remained unresolved. [Coverage pruning](../experiments/order_63/coverage_decoding.md)
resolved 851 of 1,030 archived cutoffs at the same node cap. A
[memory receipt](../workflows/memory.md) permits replay on the exact checks.

In a [fresh 256-pair feasibility pilot](../experiments/order_63/coverage_pilot.md)
on the fixed `[[126,30,10]]` presentation at 7% depolarizing noise with
perfect syndromes, coverage pruning reduced observed block cutoffs from
45/256 with packing to 9/256 at the same limit of 1,024 visits per sector.
Logical failure was 63/256 versus 51/256, an exploratory result.

In the [three-round Z memory study](../experiments/memory/statistical_evidence.md),
BP without fallback refused 7,563 of 10,000 target shots and 7,529 of
10,000 A2 shots. The observable block failure difference remained unresolved.

[Binary minimum proofs](../decoding/minimum/correction.md) verify 126-site
sector minima of nine, eight and six. [Redundant equations](../decoding/minimum/redundant.md)
give 90 more certificates in the archived comparison. [XOR triples](../decoding/minimum/price_separation.md)
settle three cases where pairs fail. In the [simplex–repetition family](../decoding/simplex/gap.md)
a growing gap survives even all redundant parity checks.

[Projection](../decoding/simplex/projection.md) leaves 85 of 284 small
queries open. An [open-chain trellis](../decoding/simplex/trellis.md)
resolves all 284. Yet on the 29-site example at independent Z-flip
probability 1/4, every lightest correction loses to a more probable
logical class for [295 syndromes](../decoding/simplex/posterior.md).
The [full decision envelope](../decoding/simplex/crossing.md#full-decision-envelope)
resolves all 4,096 syndromes, including 34 beyond the single-crossing
test. A separate physical calculation agrees on switches, ties and endpoints.

## Reproduction records

Start with the [runnable examples](../start/examples.md) and the
[local checks](development.md). The local historical files used in the
recounts are not distributed with the source tree or package. A source digest
identifies content and cannot authenticate the author. Reproducing the
original timing or numerical behavior requires the matching environment.

| Record | What a reader can check | Historical scope |
| --- | --- | --- |
| [Divisor census](../constructions/domains/distance_validation.md#recount-the-census) | Generate and recount with Python | Local recount at `9089bbc` gives 388 positive-dimension domains out of 1,618, including 18 without evidence. 288 of the 388 are ruled out at target four. |
| [Branch coverage](../experiments/order_63/coverage_decoding.md#recount-the-primary-transitions) | Bind the four transcripts to the campaign before summing transitions | Local recount of `e787f9a` inputs and three `cfb48f3` reports gives 851 resolved and 179 open out of 1,030 in each report. |
| [Redundant checks](../decoding/minimum/redundant.md#archived-study) | Compare sources and repeat with matching numerical dependencies | The `b4220f` label remains unresolved. `c625b2bc7c636ea749e0e2b5359180261ee20aa6` matches content. The archived SciPy 1.18.0 run needs separate numerical review. |

The generation commands describe new runs. The historical totals above
come from existing records. Keep the two sets of hashes separate and
leave historical replay open when original artifacts are unavailable.
