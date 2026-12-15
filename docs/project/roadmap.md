# Development and validation roadmap

The initial release is a binary-qubit research foundation. Mathematical generality in the design does not imply implementation coverage. The source API and tests define the executable scope.

## Implemented capabilities

| Layer | Available contracts | Remaining limitation |
|---|---|---|
| Code/algebra | Packed/sparse GF(2), CSS/chains, signed stabilizers, signed-sector gauge codes, validated sparse CSS | Generic exact rank can densify; efficient algorithms depend on structure |
| Construction | Ring elements/matrices, hypergraph/lifted/bicycle products, direct sums, reference codes; bounded construction/family records and uniform locality bounds | Abelian group-ring scope; no general noncommutative action compiler |
| Structured dimension | Odd-cyclic CRT, all-cyclic polynomial diagonalization with optional replay, odd-abelian and mixed-order abelian matrix ranks | Field/degree/component growth; pure 2-groups retain full-size components; backend choice remains explicit |
| Evidence | Binary rank identities, logical witnesses, portable frames, workflow checks for permutation and generator-row equivalence, and polynomial rank trace inspection | Logical upper bounds alone leave minimum weight unresolved |
| Workflow language | Bounded programs, explicit symbolic backends, typed resources, strict replay, independent inspection, and optional evidence archives | Finite instances and explicitly supplied maps; lookup by digest does not classify novelty |
| Analysis/decoding | Exact logical/erasure/locality tools, bounded distance and a verified-witness portfolio, optional numerical MILP; exhaustive/erasure/min-sum+OSD0 decoders with exact deterministic priors | Generic distance remains hard; iterative logical performance is unguaranteed |
| Experiments | Sparse perfect-syndrome simulation, bounded CSS memory circuits with explicit Pauli faults and strict Stim detector models, Wilson intervals, transactional SQLite studies | Circuit initialization remains ideal; sequential one-basis experiments do not establish fault tolerance or thresholds; no novelty classification |
| General semantics | Optional dense isometry/subsystem oracle, numerical Knill–Laflamme checks, finite CPTP channels and explicit fixed-gauge encoding preparation and fixed-CPTP-encoder recovery SDP | Exponential storage; recovery is numerical, assumes maximally mixed logical input and a fixed preparation, and does not optimize the encoder |
| Formal checking | Lean CSS syndrome and nonmembership, finite weight splitting, half-support criterion, integer coverage cuts and bounded literal replay | Python parsing and translation, complete search-tree coverage and rank certificates remain separate |

The source APIs and tests define executable coverage. Exact arithmetic, independently replayable evidence, numerical solver status, and formal proof have different guarantees; one does not silently replace another.

## Highest-value next research milestones

The catalog-to-archive path reuses a checked distance after rediscovering a
presentation. Discovery costs and mandatory transport checks are reported
separately in the [distance reuse example](../workflows/archive/distance.md). Independent
weight-three exclusions now support [exact distance four on the 32-qubit
toric code](../analysis/distance/low_weight_three.md).

A [39-trial structured study](../experiments/search/audit.md) now compares stored bounds with
fresh rank and distance evidence and checks them against an exhaustive oracle.
The 39 trials contain 28 distinct seed descriptions, grouped into seven
orbits under common cyclic automorphisms and independent translations.
On these small inputs, direct assessment finished sooner even though reusing
the anchor proofs reduced exclusion production. [Orbit comparison](../analysis/catalog/cyclic_affine.md).

The [half-support exclusion](../analysis/distance/half_support.md) supplies checked global
lower bounds above three. On periodic square lattices with 50 and 72 sites,
the lower bounds meet weight-five and weight-six logical witnesses respectively.

The [published bicycle audit](../analysis/distance/published_bicycle.md) reproduces the 72-qubit
code's exact distance six. At 90 and 144 qubits the global lower bound is six,
while the independently checked upper witnesses have weights ten and twelve.

The [sparse branch audit](../analysis/distance/syndrome_branch.md) closes the 90- and 144-qubit
gaps and independently checks distance eighteen on the 288-qubit code.
Its verified site symmetries reduce the root set before branching.

The [Lean half-support theorem](../workflows/formal/exclusion.md) now covers arbitrary
finite widths. Its companion executable checks small v3 literal instances.

The [paired BB72 decoder study](../experiments/memory/paired.md) records 81 discordant
recoveries in 1,000 shared errors at a 5% depolarizing probability. The
pointwise interval leaves the sign of the failure-rate difference open.

The [live checked study](../experiments/search/checked.md) feeds certified representative
scores back into mutation. On order 13 it found a distance-five candidate
whose checked lower bound of four tied the incumbent. Earliest-trial
tie-breaking kept the distance-four parent.

The [targeted comparison](../experiments/search/refinement.md) established that the order-13
challenger has greater distance. Its checked interval of five to six lies
strictly above the incumbent's exact distance of four. A standalone reader
can check this ordering from the archived evidence.

The [live tie-breaking study](../experiments/search/feedback.md) changed the order-13
trajectory. On the four held-out order-17 and order-19 trajectories, 11
comparisons tightened some distance intervals but selected the same parents
as the earliest-tie rule. Both policies finished with distance-five parents.

The [binomial distance primitive](../constructions/binomial/distance.md) verifies both sector
distances and dimension from a two-vector period basis. It agrees with binary
checks on all 1,596 ordered binomial pairs at orders two through eight, and
settles the eight held-out representative distances left open by depth-three
assessment. A checked structural distance currently identifies the value on
its source construction.

The [physical logical primitive](../constructions/binomial/logicals.md) realizes a shortest
period on the original qubits and checks its binary winding from sparse
incidence. At lift order 102 the minimum operator has weight three, and the
minimum conjugate for its class has weight 51. A short operator can therefore
remain useful when the output limit prevents materializing its conjugate.

The [product-group calculation](../constructions/binomial/abelian.md) intersects the two
translation constraints one cyclic coordinate at a time. Its reader checks
the component count independently using integer minors. It recovers the
`[[48,2,4]]` rectangular torus and the eight logical qubits of a disconnected
diagonal construction on 32 sites.

The [product-group physical witnesses](../constructions/binomial/product_logicals.md) use component
labels that can be recovered independently from the source. A sparse path
and its winding can be checked in the original qubit coordinates, including
when a much longer conjugate exceeds the output allowance.

The [sparse residual classifier](../constructions/binomial/residuals.md) reports both raw
syndromes and the complete componentwise logical class of a closed Pauli.
An independent reader obtains the classes by traversing the physical graph.

The [prepared residual interface](../constructions/binomial/residual_batches.md) amortizes
source verification across decoder shots. The batch receipt binds each row
to a caller-supplied workload and supports independent verification of an
explicitly stopped prefix. [Matched experiment](../constructions/binomial/prepared_residuals.md).

The [polynomial quotient primitive](../constructions/cyclic/coordinates.md) handles
arbitrary scalar binary cyclic seeds. It recovers the logical dimensions of
published generalized bicycle codes A1--A6 and verifies which stabilizer
rows separate a closed residual from its canonical representative.
[Physical and repeated-root controls](../constructions/cyclic/validation.md).

The [fixed-class trellis](../constructions/cyclic/distance/minimize.md) minimizes the
weight over physical stabilizer translates. At order 255 it certifies a
class minimum of 102 in a code with a weight-five logical in another class.
[Complete small-class census and large examples](../constructions/cyclic/distance/coset_minima.md).

The [code-wide cyclic certificate](../constructions/cyclic/distance/code_distance.md) combines
shift-orbit coverage with a physical isometry between sectors. Five class
minima cover all 15 nonzero Z labels in a 30-qubit example of distance three.
Its reader distinguishes complete coverage, exact distance and an independently
attained physical upper bound.

The [cyclic direct-sum reduction](../constructions/cyclic/direct_sum.md) verifies
the index maps for both qubit blocks and both check sectors, then transports
one component's evidence to all copies. Four shifted copies of the 30-qubit
code give a 120-qubit code with 16 logical qubits and distance three.
The remaining distance-search cost depends on the normalized component.

The [cyclic low-weight certificate](../constructions/cyclic/distance/low_weight.md) uses
periods, translated intersections and original stabilizer sums to exclude
logicals through weight three. It gives a lower bound of four on A1–A6.
On A3 the canonical upper of 16 is twice an independently verified
weight-eight witness from the quotient study. Combining separate evidence
on the same construction can narrow the interval without another search.
[Census and published controls](../constructions/cyclic/distance/low_weight_validation.md).

The [cyclic workflow](../constructions/cyclic/workflows.md) combines independent
proofs and transports their intersection to a repeated parent. It recovers
`[4,8]` on A3 and on the shifted four-copy example. The [comparison](../constructions/cyclic/workflow_validation.md)
uses preselected proofs.

The [automatic cyclic portfolio](../constructions/cyclic/distance/portfolio.md) shares one
production allowance across symbolic analysis and physical search. It closes
four of six published examples. A comparison arm that proceeds directly from
the chart to physical search reaches the same intervals, sometimes with less
work. The [measured costs](../constructions/cyclic/distance/portfolio_validation.md) motivate
testing selection policies on new candidates under matched search budgets.

The [portfolio study](../experiments/search/portfolio_selection.md) uses independently
verified scores without requiring binary expansion. Across four
[held-out streams](../experiments/search/portfolio_validation.md), the automatic policy
selected a code with higher reassessed distance once against each comparison
policy and tied it three times. All selected representatives had two
logical qubits. The fixed-term grammar did not request a minimum logical
dimension or vary the target rate.

The [cyclic divisor grammar](../constructions/domains/indexing.md) specifies both support
sizes and a common divisor, giving a lower bound on the logical dimension.
It recovers A2 at index 34 in a domain of 900 ordered pairs. A repeated
factor example imposes a rate of at least one half but also forces a
weight-two logical. [Domain validation](../constructions/domains/validation.md).

The [divisor distance ceiling](../constructions/domains/distance.md) rejects distance
at least four on 288 of the 388 small domains with positive-dimensional
members. The A3 divisor gives an upper bound of eight and the checked
A3 construction attains it. [Physical comparisons](../constructions/domains/distance_validation.md).

The [domain optimizer](../constructions/domains/optimum.md) checked the same optimum
at the published position and at an independently sampled position.
Their stacked binary check ranks differ. The analogous single-member A2 calculation
leaves a gap between the best verified member lower bound and the common
ceiling. [Domain comparisons](../constructions/domains/optimum_validation.md).

The [stabilizer support invariant](../analysis/catalog/stabilizer_support.md) rules out local
unitary equivalence up to permutation for the two 48-qubit optima.
Its independent checker still traverses all nonzero pure sector words
on a CSS input or the full nonidentity group for a signed presentation.
Equal invariants leave the comparison open.

The [affine coverage calculation](../constructions/domains/coverage.md) resolves the
anchored A2 domain by checking all 900 positions against 12 assessed
representatives. Exactly 150 have distance eight, the verified maximum.
The [scope and costs](../constructions/domains/coverage_validation.md) depend on the
prescribed common divisor and the number of explicitly checked images.

The [fixed-weight rate census](../constructions/rates/census.md) removes the requirement
to specify a single common divisor. At order 63 with five terms per seed,
788,000 anchored pairs encode at least 28 logical qubits. The
[complete spectrum](../constructions/rates/validation.md) yields 38 overlapping
minimal divisor domains. A rate-constrained distance maximum would require
an upper bound on each of them.

The [rate screen](../constructions/rates/screen.md) verifies substitution maps reducing
these 38 domains to nine representative calculations. Common words exclude
distance nine on two groups. A tighter result requires checking the
remaining groups or finding a member with a larger distance.

The [rate optimum](../experiments/order_63/optimum.md) combines seven checked affine
covers with the two common bounds. The maximum is ten at k ≥ 28, attained
at k = 30 by a single affine orbit. The [independent verification](../experiments/order_63/optimum_validation.md)
checks the individual distance and a family-wide upper bound by different
methods. Other check-weight splits, circuit performance and general
equivalence classification require separate evidence.

The [portable order-63 proof](../experiments/order_63/compact.md) reconstructs the
entire population from the family definition. Two common masks and 239
short supports suffice to exclude every other orbit through an upper
bound of eight. An isolated standard-library checker also proves distance
ten on the attaining orbit.

The [matched 126-qubit study](../experiments/order_63/decoding.md) compares A2 with
the distance-ten construction on shared physical errors. All four paired
intervals contain zero. The largest concentration of failures occurs on
trials where at least one sector needs the order-zero fallback.

[Bounded syndrome search](../decoding/branch.md) finds the unique six-site
correction in one such failure. Its BP adapter can also introduce logical
failures when a lighter correction changes the recovered logical class.
The [held-out comparison](../experiments/order_63/branch_results.md) found lower
block failure with refinement for both codes at both noise levels. The
comparison between codes remains unresolved. Many sector searches hit
the node cap, leaving a measurable cost and recovery tradeoff to study.

The [compact memory receipt](../experiments/memory/receipts.md) generalizes this comparison
to any two equal-length packed CSS codes under explicit native decoder
policies. It reproduces the four 5% paired results and also supports a
toric-code control. Full verification repeats the numerical computation.

Two [workflow operations](../workflows/memory.md) now produce and import
memory measurements. A combined order-63 program checks the exact
distance-ten result and replays a 2,000-trial recovery comparison against
the same ordered physical checks.

The [coverage bound](../experiments/order_63/coverage_decoding.md) resolves 851 of
1,030 archived stalled-sector search cutoffs under the same node cap.
It preserves completed minimum corrections and their tie order. Fresh
errors are needed to measure the recovery effect independently.

The [Lean coverage proof](../workflows/formal/coverage.md) checks local exclusions
from integer prices. It covers both a whole search node and a specified
child. Exhaustiveness of a complete decoding tree remains a separate
obligation.

[Global binary correction certificates](../decoding/minimum/correction.md) combine
integer prices with row-span parity. The complete Lean checker verifies
126-site sector minima of nine, eight and six. A four-site example
shows a gap in the original-row price relaxation.

[Redundant checks](../decoding/minimum/redundant.md) close the four-site gap and
provide 90 more certificates on the archived packing successes. The
Lean transfer theorem checks the row combinations before concluding
minimality for the original system.

The [price separation](../decoding/minimum/price_separation.md) resolves the three
remaining examples. Integer site charges rule out the pair price
criterion, while selected XOR triples certify weight nine. Extending
the available row combinations further need not make fractional
coverage exact.

The [simplex–repetition construction](../decoding/simplex/gap.md) gives a growing
gap even with every redundant parity equation. The sparse implementation
retains maximum check weight and qubit degree at most seven. For the
selected syndrome, minimum corrections occur in distinct logical classes.

The [projection decoder](../decoding/simplex/projection.md) solves any single-slice
syndrome and reports physical bounds on arbitrary inputs. The finite
oracle left 85 of 284 multi- and single-slice queries with open weight
intervals. Simultaneous optimization of the slice and edge choices
could resolve more cases.

The [open-chain trellis](../decoding/simplex/trellis.md) now answers every one
of the 284 small queries and checks five further cases against explicit
edge transitions. Its state space is exponential in the seed check
rank. Counting minimum corrections still leaves the total likelihood
of each logical class undetermined.

The [logical posterior calculation](../decoding/simplex/posterior.md) sums the
entire Z-stabilizer class under rational independent flip probabilities.
At p = 1/4, the 29-site example has 295 syndromes where every
minimum-weight choice loses to a more probable class.

The [class spectrum and crossover](../decoding/simplex/crossing.md) analysis
certifies the decision throughout 0 < p < 1/2 for 4,062 of the
4,096 syndromes. Another 34 cases retain three competing groups.

The [full decision envelope](../decoding/simplex/crossing.md#full-decision-envelope)
resolves those 34 and covers both halves of the channel range. A
separate physical checker agrees on all switch brackets and ties.

Distance bounds, external decoder comparisons and fault-tolerant extraction remain experimental targets. Prioritize each when it exercises a concrete transport, comparison or evidence requirement in those programs.

Noncommutative actions, prime-power qudits, bosonic approximations, and dynamical codes should follow a concrete question requiring them. A general optimizing compiler or GPU backend needs a measured bottleneck and stable transformation contracts first.

## Immediate research questions

- Can symbolic quotient-ring operations eliminate enough repeated rank computations across a family to outperform repeated explicit expansion?
- Which construction rewrites preserve not only homology but the physical weight metric and sparse measurement presentation?
- Can independently checked logical witnesses and complete-layer search bounds provide useful short certificates for solver portfolios?
- Which small-size parameter gains survive ancilla, extraction-depth, and connectivity costs?
- How much search quality is gained by preserving a construction grammar compared with unconstrained matrix mutation at equal compute budget?
- Can proof obligations for family-level locality and dimension be generated compositionally, while leaving distance to specialized theorems?

These are proposed experiments and theorem targets, not established contributions.

## Benchmark suite

Use exact known small codes as correctness fixtures: repetition sectors, Steane, five-qubit stabilizer, small toric products, and Bacon–Shor gauge parameters. Include dependent checks, no checks, zero logical qubits, inconsistent signs, noncommuting checks, asymmetric matrices, and degenerate seeds.

For algebra scaling, sweep seed sizes and lift orders. Report rank/elimination time, construction time, peak memory, density before and after elimination, and expanded dimension. Compare packed arithmetic against an independent dense GF(2) oracle on small instances, then against a mature backend on larger ones.

For distance scaling, compare exhaustive enumeration and optimization under equal budgets. Report the entire bound interval and number of verified candidates, not just the best witness. Keep failure and timeout cases in the dataset. For search, compare random valid sampling, parameter-local search, and agent proposals with a shared budget and held-out family parameters.

For decoder scaling, report block failure and logical failure separately, plus residual verification. Sweep physical error probability and block size under the same noise model. Give confidence intervals even when zero failures occur. Preserve failed decode counts and timeouts instead of discarding those trials.

Performance results should be generated into ignored output directories. Commit scripts, schemas, parameters, and small hand-verifiable fixtures. Cite literature with public DOI/arXiv URLs; any downloaded copies are a disposable local cache.

## Formalization boundary

The current Lean project proves the CSS parity-witness checker, the half-support criterion and soundness of bounded literal exclusion replay. Next proof targets include faithful parsing/translation, rank-certificate identities, and selected construction identities; asymptotic distance theorems require their own hypotheses and mathematical development. Keep toolchains pinned and certificates replayable independently of their producer.

A proved abstract identity does not automatically verify Python parsing, bit ordering, serialization, or a numerical solver. State the trusted boundary explicitly and test the translation between representations.
