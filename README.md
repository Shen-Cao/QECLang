# QECLang

> [!NOTE]
> This project is incomplete and still under development. Most of the code was
> vibe-coded (written with heavy AI assistance) and still awaits thorough human
> review.

Structured primitives for quantum error correction research: exact binary
algebra, representation-aware constructions, bounded analysis, and reproducible
experiments. This is a research foundation, not a complete QEC compiler or a
claim of a new code family.

A universal finite-dimensional **semantic** description exists using an
encoding isometry or logical algebra. It generally costs exponential storage.
Efficient work therefore uses specialized representations with explicit
lowering contracts. CSS codes correspond to **based** chain complexes; their
homology counts logical qubits, while nontrivial cycle and cocycle weights
control distance. General stabilizer, subsystem, bosonic, and dynamical codes
require additional structure. See [the design](docs/foundations/design.md) and
[research analysis](docs/foundations/research.md) for definitions and primary references.

## Finite research result

QECLang verified a [binary generalized bicycle code with parameters `[[126,30,10]]`](examples/constructions/cyclic_126_30_10.json).
For cyclic order 63, five terms in each seed and at least 28 logical qubits,
the maximum distance is ten. The computation covers 125,102,880 ordered
support pairs. At exactly 28 logical qubits the maximum is eight.
[Research note](report/order_63.tex) · [Portable proof](docs/experiments/order_63/compact.md) ·
[Reproduction guide](docs/experiments/order_63/optimum.md) ·
[Verification and scope](docs/experiments/order_63/optimum_validation.md).

## Install and run

Python 3.11 or newer is required. The exact binary core has no runtime dependencies.

```sh
python -m pip install -e '.[dev]'
python -m pytest
python -m ruff check .
qeclang inspect --code steane
qeclang distance --code five --max-weight 3
qeclang distance --code steane --method portfolio --heuristic-seed 7
qeclang simulate --code steane --probability 0.01 --trials 1000 --seed 7
qeclang simulate --code toric --size 5 --decoder bp-osd0 --trials 100 --seed 7
```

Use `pip install -e .` for the core alone, or `pip install -e '.[numeric]'` for
dense semantic checks and SciPy/HiGHS optimization. The `dev` extra includes
these numerical dependencies. Install `pip install -e '.[sdp]'` for fixed-encoding
recovery optimization with CVXPY/SCS. No commercial solver or machine-specific
setup is required.
Install `pip install -e '.[circuits]'` for the tested Stim 1.16 circuit backend.
The [optional qLDPC adapter](docs/analysis/catalog/qldpc_adapter.md) uses `pip install -e '.[qldpc]'`.
It exchanges positive binary CSS check arrays with qLDPC 0.4.1. The core
interpreter and reference catalog also work in a dependency-free installation.

```python
from qeclang.constructions import hypergraph_product, repetition_check
from qeclang.analysis import css_distance, css_logicals, css_profile

code = hypergraph_product(repetition_check(3), repetition_check(4))
assert (code.n, code.k) == (18, 1)
assert code.to_chain_complex().betti_numbers[1] == code.k
print(css_profile(code))
print(css_logicals(code))
print(css_distance(code, "x", max_weight=3, max_candidates=100_000))
```

## Implemented scope

A typed, data-only program can compute a distance interval, certify its logical
witness, and carry that witness through a qubit relabeling. The example also
passes through based-chain and sparse representations. Run it twice to compare
the recorded artifacts, checks, and budget usage under the same runtime:

```sh
mkdir -p results
qeclang run examples/programs/transport.json > results/transport-run.json
qeclang run examples/programs/transport.json --replay results/transport-run.json
qeclang run examples/programs/transport.json --inspect results/transport-run.json
```

See [workflow programs](docs/workflows/programs.md) for the supported operations, the
meaning of partial results, and the trust boundary for replay.

The [cyclic rank program](examples/programs/cyclic_rank.json) constructs a
twelve-qubit lifted product from polynomial seeds. Its saved rank traces let
the inspector verify the two logical qubits independently. A separate node
compares the explicit binary presentation with the seed action on physical
coordinates. [Evaluation on small CSS codes](docs/workflows/validation/execution.md)
compares direct execution, artifact handling, replay, and inspection.

Use the [evidence archive](docs/workflows/archive/archive.md) to retain a program and its run for a
later session. Publication is an explicit operation. Readers fetch a bundle by
digest and independently inspect its claims under their own limits. A checked
prefix can retain a parameter proof when a subsequent binary expansion was
refused.

The [cross-run reuse example](examples/reuse_upper.py) imports a checked witness
from storage, proves equality of the old and new CSS generator spaces, and
emits a certificate on the new presentation with zero new search candidates.
The [comparison with fresh target analysis](docs/workflows/validation/reuse.md)
reports both the resulting bounds and the costs of deriving and checking maps.

The [Steane distance program](examples/programs/exact_steane.json) also produces
independent lower-bound evidence. Its [column checks](docs/analysis/distance/low_weight.md) exclude
nontrivial X and Z operators of weights one and two. Joining these exclusions
with the two weight-three upper witnesses certifies full CSS distance three.
The [32-qubit toric program](examples/programs/exact_toric_4.json) goes one
weight further. It excludes weight-three logicals in both sectors using
syndrome-class triples and combines those proofs with weight-four witnesses.
The [distance-four example](docs/analysis/distance/low_weight_three.md) includes separate
checks of the two ranks and exhaustive small-support comparisons.
An [archived distance proof](docs/workflows/archive/distance.md) can be reconstructed and
transported to an explicitly equivalent measurement presentation. The target
claim identifies its source interval and the physical relation used.

Use `qeclang catalog list` to inspect the small [reference corpus](docs/analysis/catalog/reference_cases.md).
`qeclang catalog lookup CODE.json` checks a candidate against those actual
presentations, returning explicit generator maps where the check lists differ.
Results distinguish [parameter matches, verified equality and unresolved comparisons](docs/analysis/catalog/lookup.md).
`qeclang catalog recognize CODE.json` searches for an unknown permutation
of the physical qubits and returns the generator maps for each verified match.
A [distance reuse program](docs/workflows/archive/distance.md) can use a selected match
to carry an archived sector or full distance interval to the candidate.
The [qLDPC comparison](docs/analysis/catalog/qldpc_comparison.md) reports rank and sector-distance
checks on the corpus and gives the coordinate conventions used to compare independent constructors.
For scalar cyclic lifted products, `qeclang orbit SOURCE.json TARGET.json`
compares seed supports under a common group automorphism and independent
translations. Add `--emit-relation` to obtain the two-block qubit map and
the generator maps for [checked proof reuse](docs/analysis/catalog/cyclic_affine.md).

`qeclang catalog bb list` shows the seven bivariate bicycle constructions
from Bravyi et al. Run `qeclang catalog bb audit bb_72` to reproduce
`[[72,12,6]]` from checked ranks, regional logical witnesses, and global
weight exclusions. The [published-code comparison](docs/analysis/distance/published_bicycle.md)
separates literature values from independently established intervals.
The [sparse branch checker](docs/analysis/distance/syndrome_branch.md) also certifies distances
ten, twelve and eighteen on the 90-, 144- and 288-qubit presentations. It checks stabilizer
leaves and regenerates the remaining branches under a reader-supplied budget.

| Layer | Available functionality |
|---|---|
| Exact algebra | Immutable packed and sparse GF(2) matrices; exact packed rank, kernel, solve, products; guarded conversions and optional SciPy interchange |
| Code representations | CSS, based three-term complexes, signed Pauli stabilizers, subsystem gauge modules with optional signed center sectors |
| Symbolic constructions | Finite abelian group algebra and block matrices, multiplication/adjoints, regular-representation lowering, symbolic locality, replayable family manifests |
| Code families | Hypergraph and commutative lifted products, abelian bicycle codes, direct sums, toric and Bacon–Shor families; Steane, Shor and five-qubit fixtures |
| Transformations | Physical permutations, Hadamard duality, check reduction, chain maps, induced homology and quasi-isomorphism checks |
| Analysis | Exact cyclic/abelian dimension backends, certified portable logical frames, rank/locality/erasure analysis, bounded distance and verified CSS upper-bound heuristics; optional MILP |
| Decoding | Bounded minimum-weight and erasure decoders; sparse min-sum BP with optional order-zero reliability fallback; independent CSS sectors and perfect-syndrome simulation |
| General semantics | Optional dense isometries, Knill–Laflamme checks, immutable Kraus channels, explicit Choi/gauge preparation, and fixed-encoding recovery SDP |
| Evidence | Independently checked rank/logical certificates, Lean CSS witness theorem and bounded concrete replay |
| Experiments | Versioned JSON, CLI, resumable SQLite search studies, seeded candidate generation and timing scripts |
| Circuits | Bounded sequential CSS extraction, explicit Pauli fault locations, strict Stim detector models, and streamed logical-failure sampling |

`distance.status == "exact"` denotes an exact finite search result. A stopped
search reports a bound interval and a logical witness; it does not report an
unproved distance. Codes with no logical qubits use `no_logicals`. MILP uses
separate `solver_optimal` evidence because numerical optimization is not a
formal arithmetic proof. Read [API conventions](docs/foundations/api.md) before interpreting
results.

The [distance portfolio](docs/analysis/distance/portfolio.md) combines rigorous exhaustive
lower bounds with verified heuristic/solver upper witnesses. Numerical MILP
lower bounds remain separate; a heuristic score is never reported as a proof.

A finite check-weight profile does not prove that a family is qLDPC. The packed
backend is intended for small and moderate instances, and elimination can
become dense. Enumeration is exponential and bounded; decoding is a reference
baseline, not a scalable general qLDPC decoder. The initial circuit backend models
explicit Pauli faults and ideal initialization; optimized fault-tolerant schedules,
threshold studies, noncommutative lifted products, qudits, and bosonic/dynamical execution remain
research work described in the [roadmap](docs/project/roadmap.md).

## Reproducible experiments

`qeclang checked-study run` selects candidates using independently checked
distance and rank evidence. Its [resumable study](docs/experiments/search/checked.md)
keeps raw proposals separate from the canonical representatives it scores.
Use `qeclang checked-study decide` to spend additional work on a pair of
trials and save a distance comparison that can be checked offline.
See the [order-13 comparison and reproduction commands](docs/experiments/search/refinement.md).

`qeclang feedback-study run` can use a verified distance improvement to
break a tie before generating the next mutation. Each trial records its
parent decision and the work charged to the search. [Live search experiment](docs/experiments/search/feedback.md).

For a scalar lift with two terms per seed over a finite product of cyclic
groups, `qeclang binomial-distance` computes exact dimension and distance
from the seed exponents. The certificate gives the period lattice of the
two translations and can be checked without constructing the binary matrices.
[Cyclic example](docs/constructions/binomial/distance.md) · [Product groups and rectangular tori](docs/constructions/binomial/abelian.md).

`qeclang binomial-logical` realizes a shortest logical in either CSS sector
on a selected connected component. It can also construct a lightest
anticommuting partner for the chosen logical and export a native witness
for a bounded packed presentation. [Cyclic witnesses](docs/constructions/binomial/logicals.md) ·
[Product-group components and physical witnesses](docs/constructions/binomial/product_logicals.md).

`qeclang binomial-residual` takes a sparse Pauli error and an optional
correction. It returns the violated physical checks or, for a closed residual,
the winding class on each affected component. A saved result can be checked by
traversing the physical edges. [Residual classification and decoder study](docs/constructions/binomial/residuals.md).
For repeated shots, `qeclang binomial-residual batch` prepares one geometry
and saves one proof for the ordered workload. [Batch execution and inspection](docs/constructions/binomial/residual_batches.md).

`qeclang cyclic-quotient` handles scalar cyclic seeds of any support size.
It certifies the dimension, extracts logical coordinates from physical errors,
and constructs physical representatives and anticommuting witnesses. The
included A2 example reproduces the dimension of a published 126-qubit code.
[Polynomial coordinates and CLI](docs/constructions/cyclic/coordinates.md) · [Physical validation](docs/constructions/cyclic/validation.md).
For a specified logical class, `cyclic-quotient minimize` can certify its
least physical weight by a periodic trellis search. [Class minima, witnesses and limits](docs/constructions/cyclic/distance/minimize.md).
Use `cyclic-quotient distance` for a code-wide interval and a record of which
logical classes were covered. [Cyclic orbit distance](docs/constructions/cyclic/distance/code_distance.md).
For a lower bound independent of orbit coverage, `cyclic-quotient low-weight`
checks physical weights through three from the two seed patterns. It gives
`[4,20]` on A2. [Symbolic exclusions](docs/constructions/cyclic/distance/low_weight.md) ·
[Physical validation](docs/constructions/cyclic/distance/low_weight_validation.md).

`cyclic-components` recognizes repeated scalar cyclic summands from the seeds.
It verifies the original qubit and check labels and transports one component's
dimension and distance evidence to the full code. [Direct-sum example and CLI](docs/constructions/cyclic/direct_sum.md).

Use `cyclic-quotient program` to combine a chart with low-weight, logical and
orbit receipts. `archive reuse-cyclic` recovers a selected proof for another
parent with the same component. [Workflow and archive example](docs/constructions/cyclic/workflows.md) ·
[Published examples with binary expansion disabled](docs/constructions/cyclic/workflow_validation.md).

`cyclic-portfolio run` chooses proofs under a shared production budget and
emits an independently inspectable program. It can use a physical CSS
exclusion on a checked cyclic component. The [published-code comparison](docs/constructions/cyclic/distance/portfolio_validation.md)
certified A2, A3, A4 and A6, including `[[900,50,15]]`. [Portfolio CLI and limits](docs/constructions/cyclic/distance/portfolio.md).

`portfolio-study` ranks cyclic proposals using verified bounds and symbolic
locality. It records parent choices and supports independent trajectory
inspection. [Search and resume](docs/experiments/search/portfolio_selection.md) ·
[Held-out comparison and a checked 54-qubit example](docs/experiments/search/portfolio_validation.md).

`cyclic-domain` counts and indexes fixed-weight seed pairs whose syndrome
polynomials share a prescribed divisor. This guarantees a minimum logical
dimension before distance evaluation. [Construction and CLI](docs/constructions/domains/indexing.md) ·
[Counts, published positions and a distance-two example](docs/constructions/domains/validation.md).
Use `cyclic-domain bound` to [exclude unattainable distance targets](docs/constructions/domains/distance.md)
before indexing the domain. A selected member can export its physical logical
and opposite-sector partner for workflow inspection.
The [domain optimizer](docs/constructions/domains/optimum.md) combines a common
ceiling with a checked member lower bound. It certifies a maximum distance
of eight in a [domain of 182,329 ordered pairs](docs/constructions/domains/optimum_validation.md).
The [minimum stabilizer support comparison](docs/analysis/catalog/stabilizer_support.md)
distinguishes two attaining codes under products of single-qubit unitaries
and permutations of the physical sites.
An [affine coverage proof](docs/constructions/domains/coverage.md) instead checks
distance intervals across a whole indexed population. Twelve representative
assessments resolve all 900 positions of the [anchored A2 domain](docs/constructions/domains/coverage_validation.md).

`cyclic-rate census` counts possible logical dimensions at fixed seed weights.
It can export divisor domains covering all pairs above a rate threshold.
[Specification and verification](docs/constructions/rates/census.md) ·
[Order-63 dimension distribution](docs/constructions/rates/validation.md).
The [rate screen](docs/constructions/rates/screen.md) verifies whole-domain
bijections and rules out requested distance targets by common logical words.

`qeclang decode-pair` compares two equivalent CSS presentations on identical
physical errors. The [BB72 experiment](docs/experiments/memory/paired.md) includes
verified individual recoveries and paired failure-rate intervals.
[`qeclang decode-matched`](docs/experiments/memory/matched.md) compares equal-length
codes with independent logical frames, including the [126-qubit decoder
study](docs/experiments/order_63/decoding.md).
[`qeclang decode-syndrome`](docs/decoding/branch.md) searches for
minimum-weight binary corrections under separate weight and node limits.
The [Lean coverage checker](docs/workflows/formal/coverage.md) verifies local
exclusions from two recorded 126-site search states.
[`qeclang minimum-correction`](docs/decoding/minimum/correction.md) can also prove
global minimum Hamming weight for a supplied binary syndrome.
Three [price separation examples](docs/decoding/minimum/price_separation.md) show why
triple XOR checks can prove more than all pairs in this relaxation.
The [simplex–repetition family](docs/decoding/simplex/gap.md) exhibits a growing
gap even when every redundant parity equation is available.
[Projection](docs/decoding/simplex/projection.md) and [exact trellis decoding](docs/decoding/simplex/trellis.md)
address different sizes of the same family.
The [logical posterior example](docs/decoding/simplex/posterior.md) gives an
exact case where a heavier correction improves recovery.
The [crossover calculation](docs/decoding/simplex/crossing.md) certifies the
noise probability at which its preferred logical class changes.
The [full decision envelope](docs/decoding/simplex/crossing.md#full-decision-envelope)
covers every syndrome of the 29-site example under independent Z noise.
The [held-out fallback study](docs/experiments/order_63/branch_results.md) measures
changes in block failure and decoder cost on both codes.
[`qeclang memory-pair`](docs/experiments/memory/receipts.md) produces compact receipts
for independently replaying a specified decoder comparison.

```sh
mkdir -p results
qeclang export --code steane results/steane.json
qeclang inspect --input results/steane.json
qeclang search --orders 3 3 --terms 3 --trials 10 --seed 7 > results/search.jsonl
python scripts/benchmark.py --sizes 3 5 10 20 > results/benchmark.jsonl
python scripts/benchmark_sparse.py --size 1000 --degree 3 > results/sparse.jsonl
python examples/structured_codes.py
python examples/sparse_lifted.py
python examples/family_analysis.py --manifest results/family.json
qeclang family results/family.json --lift 31 --backend abelian
qeclang study results/study.sqlite3 --trials 20 --strategy mutate --seed 7
qeclang study-audit results/study.sqlite3 --trial 0 > results/trial-0-audit.json
```

See [decoding methods](docs/decoding/methods.md) for iterative decoder assumptions and
the distinction between syndrome convergence and logical success.

The optional [circuit-memory workflow](docs/experiments/memory/circuits.md) preserves raw detector
hyperedges and explicit noise/boundary assumptions:

```sh
qeclang circuit-memory --code steane --basis z --rounds 3 --trials 100 --seed 7 \
  --two-qubit-error 0.001 --measurement-error 0.001 --fallback osd0 \
  --stim-output results/memory.stim
```

This prepares a known logical state and measures one logical basis per run.
It does not claim arbitrary-input encoding, fault tolerance, or a threshold.

Candidate records include construction parameters, seed, code, algorithm
budgets, bound statuses and witnesses. These are candidates, not automatically
novel or inequivalent codes. Generated results are ignored by Git.

For optional general-noise experiments, see [channels](docs/foundations/channels/maps.md) and
[recovery optimization](docs/foundations/channels/recovery.md). Run
`python examples/recovery_sdp.py --noise amplitude_damping` after installing the
`sdp` extra. Its primal/dual objectives and residuals are numerical evidence;
conversion to a recovery channel requires an explicit repair policy when needed.

[Family contracts](docs/constructions/families.md), [study persistence](docs/experiments/search/studies.md),
and [formal verification scope](docs/workflows/formal/parity.md) describe the respective trust and
resource boundaries. The abelian backends have separate field/component limits;
pure power-of-two groups can still require full-size components.

## Repository map

- `src/qeclang/`: composable library modules and CLI.
- `tests/`: exact small-instance oracles, regression and integration checks.
- `examples/`, `scripts/`: runnable examples and experiment drivers.
- `docs/`: design, research, API conventions and development guidance.
- `report/`: modular LaTeX research report with public-source bibliography.
- `references/`: optional ignored local literature cache; citations use public URLs.

See [development instructions](docs/project/development.md) for validation and report
building. No research novelty, asymptotic distance theorem, or end-to-end
formal verification is claimed by the implementation.
