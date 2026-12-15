# Typed workflows, artifacts, and replay

`qeclang.program.v1` describes a closed, data-only DAG of QEC operations. The first dialect connects a CSS literal to based-chain and sparse representations, physical permutations, bounded distance analysis, logical upper-bound witnesses, and explicit witness transport. Its interpreter calls the existing reference kernels and records the relation and evidence checks around them.

```sh
mkdir -p output
qeclang run examples/programs/transport.json > output/transport-run.json
qeclang run examples/programs/transport.json --replay output/transport-run.json
```

The first command emits `qeclang.run.v1`; the second emits `qeclang.replay.v1` with `matches`. Exit status zero means execution completed, or replay matched, respectively. A refusal or mismatch uses exit status two. An execution can complete with a bounded distance interval: completion does not imply an exact distance or that every optional check ran.

## Program contract

A program has exactly `schema`, `nodes`, and `outputs`. Each node has `id`, `op`, `inputs`, and `params`. References must name earlier nodes, identifiers must be unique, and requested outputs must exist. Parsing validates the operation signatures and parameter shapes without constructing codes or running analysis.

| Operation | Input → output | Parameters and meaning |
|---|---|---|
| `lift.literal` | none → `lift` | `construction`: canonical finite abelian lifted-product seeds |
| `lift.cyclic_component` | `lift` → `lift` | `certificate` binds a scalar cyclic parent to a normalized direct summand and its multiplicity |
| `lift.parameters` | `lift` → `parameters` | `backend`, `max_steps`, `record_operations`: symbolic dimension analysis of this instance |
| `lift.import_binomial_distance` | `lift` → `structural_distance` | `certificate` supplies a reduced period-lattice basis and exact CSS parameters on a scalar finite-abelian lift with two binomial seeds. |
| `lift.import_cyclic_chart` | `lift` → `cyclic_chart` | `certificate` supplies both polynomial sector charts for one scalar cyclic lift |
| `lift.cyclic_elementary` | `lift` → `cyclic_distance_claim` | Empty parameters. Check for a monomial seed or two empty seeds. |
| `lift.cyclic_chart_distance` | `lift`, `cyclic_chart` → `cyclic_distance_claim` | Empty parameters. Use the canonical Z representative or establish zero logical dimension. |
| `lift.import_cyclic_logical` | `lift`, `cyclic_chart` → `cyclic_distance_claim` | Compact `record` for a nonzero class and its physical partner |
| `lift.import_cyclic_low_weight` | `lift`, `cyclic_chart` → `cyclic_distance_claim` | Compact `record` of exclusions through at most weight three and an upper bound |
| `lift.import_cyclic_distance` | `lift`, `cyclic_chart` → `cyclic_distance_claim` | Compact `record` of logical orbit coverage and class evidence |
| `lift.cyclic_from_binomial` | `lift`, `structural_distance` → `cyclic_distance_claim` | Empty parameters. Require a single cyclic factor. |
| `lift.cyclic_intersection` | `lift`, two `cyclic_distance_claim` → `cyclic_distance_claim` | Empty parameters. Intersect claims on this exact source. |
| `lift.cyclic_transport` | parent and child `lift`, child `cyclic_distance_claim` → `cyclic_distance_claim` | Empty parameters. Require the checked direct component edge. |
| `lift.cyclic_exclusion` | `lift`, `cyclic_distance_claim`, `css`, `exclusion` → `cyclic_distance_claim` | Empty parameters. Require a checked direct expansion and a completed imported physical exclusion. |
| `lift.cyclic_from_css` | `lift`, `cyclic_distance_claim`, `css`, `distance_claim` → `cyclic_distance_claim` | Empty parameters. Intersect with a verified interval on the direct expansion. |
| `lift.css` | `lift` → `css` | Empty parameters; explicit, guarded binary expansion |
| `css.literal` | none → `css` | `code`: existing `qeclang.code.v1` CSS support lists |
| `css.chain` | `css` → `chain` | Empty parameters; `d1=Hx`, `d2=Hzᵀ` |
| `chain.css` | `chain` → `css` | Empty parameters; inverse based representation |
| `css.sparse` | `css` → `sparse_css` | Empty parameters; preserve ordered check supports |
| `sparse.css` | `sparse_css` → `css` | Empty parameters; guarded packed materialization |
| `css.permute` | `css` → `css` | `permutation`: old site `i` maps to `permutation[i]` |
| `css.distance` | `css` → `distance` | `sector`, `max_weight`, `max_candidates` |
| `css.memory_pair` | `css`, `css` → `memory_pair` | `request` selects a fixed [memory experiment](memory.md) on equal-length inputs |
| `css.import_memory_pair` | `css`, `css` → `memory_pair` | Replay a supplied `receipt` against the stated `request` on both ordered presentations |
| `css.witness` | `css`, `distance` → `witness` | Empty parameters; verify the supplied upper witness |
| `css.witness_distance` | `css`, `witness` → `distance_claim` | Empty parameters. A checked nontrivial logical of weight `w` establishes a finite interval `[1,w]`. |
| `css.transport` | source `css`, target `css`, `witness` → `witness` | `permutation`: verify the relationship and relabel both operator and dual |
| `css.import_witness` | `css` → `witness` | `certificate` and optional `origin`: verify a supplied certificate on this presentation |
| `css.rebase_witness` | source `css`, target `css`, `witness` → `witness` | `x_forward`, `x_reverse`, `z_forward`, `z_reverse`: check two-way generator inclusions and rebind the unchanged words |
| `css.exclude` | `css` → `exclusion` | `sector`, a positive weight `through`, and `max_steps` select a bounded exclusion or counterexample search |
| `css.exclude_sparse` | `css` → `exclusion` | The same weight and work inputs select syndrome-guided branching. Optional `permutations` propose physical symmetries for the reader to verify. |
| `css.combine_distance` | `css`, `exclusion`, `witness` → `distance_claim` | Empty parameters; combine independently verified, source-matched lower and upper premises |
| `css.full_distance` | `css`, X and Z `distance_claim` → `distance_claim` | Empty parameters; combine checked finite sector intervals using the CSS distance identity |
| `css.import_exclusion` | `css` → `exclusion` | `record`, optional `origin`; verify a supplied complete exclusion against the source |
| `css.transport_distance` | source `css`, target `css`, `distance_claim` → `distance_claim` | `relation` selects a supplied permutation or generator-space map preserving the physical metric |

Distance and witness nodes have nominal source bindings. Even identical CSS data reached through a different node is a different nominal source; reuse across nodes needs explicit transport, including an identity permutation when appropriate. Runtime checks also bind evidence to the exact mathematical presentation. Thus deduplicating equal artifacts does not erase the program's source bindings.

`Program.from_dict`, `Program.loads`, and `Program.load` enforce `ProgramLimits`: input/canonical bytes, JSON nesting and item counts, integer/string lengths, node and dependency depth, reference/fan-out counts, and literal dimensions. Unknown operations, unknown fields, forward references, cycles, duplicate JSON keys, and nonfinite numbers are rejected. No expression evaluation, dynamic imports, arbitrary callbacks, or plugin dispatch is part of this dialect. Literal commutation and mathematical conversion relations are checked at execution, not inferred from parsing success.

The [cyclic program builder](../constructions/cyclic/workflows.md) converts standalone receipts into compact records by sharing one checked chart. Each import is mandatory, even with optional relation checks disabled.

## Identities and artifact payloads

`workflow.artifacts.describe(kind, value)` returns `kind`, `digest`, and `payload`. The digest is SHA-256 of UTF-8 canonical JSON for

```text
{"schema":"qeclang.workflow.artifact.v1","kind":kind,"payload":payload}
```

Canonical JSON sorts object keys, uses compact separators and ASCII escapes, and rejects nonfinite numbers. Payload schemas are included in that hash. Code, chain, and sparse-code names are omitted from the payload entirely; equal content digests therefore cannot retain conflicting decorative labels. Check order, redundant/zero rows, physical coordinate order, X/Z labels, and empty dimensions remain significant.

| Artifact kind | Payload |
|---|---|
| `css` | `qeclang.code.v1` CSS support lists without `name` |
| `sparse_css` | The same support-list schema, produced directly from sparse rows without packed lowering; its artifact kind gives it a different digest |
| `chain` | `qeclang.workflow.chain.v1`: degree order `[0,1,2]`, dimensions, column-vector action, and shaped `d1`/`d2` support rows |
| `distance` | `qeclang.workflow.distance.v1`: source presentation fingerprint, CSS sector, and every `DistanceResult` field |
| `witness` | Existing `qeclang.certificate.v1` logical-certificate record |
| `memory_pair` | [`qeclang.memory_pair_receipt.v1`](../experiments/memory/receipts.md) with a fixed request, recovery counts and commitments to all decisions |

Distance payloads preserve `status`, lower/upper bounds, witness, completed weight layers, and candidate count. Their digests identify that entire result record, including search evidence. `no_logicals` carries no finite distance. The serializer checks record consistency but cannot prove that the claimed search was performed or that a witness pairs correctly with the source checks. Independent verification is recorded by the executor, not earned by hashing a record.

Four identities serve different purposes: node identifiers express nominal dependencies; the program fingerprint binds the canonical declaration; artifact digests bind typed payloads; and certificate/distance `source` fields use the existing presentation fingerprint. These hashes are not interchangeable, code-equivalence classifiers, proof certificates, or authenticity signatures. Program names/identifiers remain part of program identity even when a decorative code name is excluded from artifact identity.

## Completion, claims, and assurance

A run retains a `trace`, an `artifacts` map keyed by digest, and an `outputs` map from available requested node IDs to digests. Equal artifacts are stored once; every executed node still has its own trace entry. Failed or unavailable outputs are omitted. Each trace step records its operation, input digests, execution status, output digest when available, evidence, and counter consumption.

| Dimension | Interpretation |
|---|---|
| Execution status | `completed`, `budget_exhausted`, `verification_failed`, `evidence_unavailable`, or `invalid_input` |
| Mathematical result | Exact sector distance, a bounded interval, no logicals, or a particular upper-bound witness |
| Assurance | `core_validated`, `producer_computed`, `relation_checked`, `independently_checked`, `not_requested`, or optional-check `budget_exhausted` |

Distance results are `producer_computed`, including exact results from exhaustive layer exclusion. A separately constructed witness can earn `independently_checked` assurance for its instance-specific **upper bound**. It does not independently certify the distance lower bound or a family theorem. A zero-logical result is valid distance-analysis output, but asking it for a finite logical witness returns `evidence_unavailable`.

Optional conversion checks compare source and target data without invoking the producing conversion or recomputing rank/distance. Exact boundary/support identities or a checked coordinate bijection imply the listed physical-basis, syndrome, quotient, and Hamming-metric guarantees. These are exact Python relational checks, not Lean-verified implementation proofs. Physical permutation preserves Hamming weight; no hardware embedding or geometric-locality guarantee is added.

`verify_relations=False` skips those optional checks. Exhausting their budget also leaves a usable value with explicit unverified assurance. In either case, source/target admission checks and mandatory witness verification remain in force. Witness transport always verifies the permutation relationship, the original certificate, and the resulting target certificate. It transports an upper witness only.

## Execution budgets

`ExecutionLimits` separates cumulative counters from per-operation size ceilings:

- `max_candidates` is shared across distance nodes; each node also has its own candidate request. A zero remaining candidate allowance can still produce an algebraic upper witness and a conservative interval.
- `max_optional_checks` counts optional conversion relation checks. `max_transports` separately bounds mandatory transport calls, including when optional checks are disabled.
- `max_validation_work` meters the sparse validator's incidence-work proxy.
- `max_artifact_bytes` limits retained canonical artifact bytes, charging identical digests only once. Serialization occurs before this charge; the limit is not a preallocation, trace-size, or peak-memory bound.
- `max_axis`, `max_matrix_bits`, and `max_basis_bits` are individual operation ceilings. `ledger.peak_requested` records the largest attempted values, including refused attempts.

The ledger records the caller's limits and consumed counts. Check/transport counts do not count their internal arithmetic instructions, and candidate limits exclude basis construction. These controls are neither a wall-clock deadline nor a complete process-memory guarantee. A hard refusal stops later nodes while preserving earlier published artifacts and available requested outputs.

## Replay contract

```python
from qeclang.workflow import ExecutionLimits, Program, execute, replay

program = Program.load("examples/programs/transport.json")
limits = ExecutionLimits(max_candidates=28)
record = execute(program, limits=limits)
assert replay(program, record, limits=limits)
```

Replay reruns the program under caller-supplied execution limits and the caller's optional-check policy. It never adopts policy from the supplied record. A match requires the same program fingerprint, execution policy, package-source hash, Python implementation/version, and the entire canonical run record: trace, evidence, budgets, payloads, digests, and available outputs. It can match a recorded refusal or bounded result as well as a successful exact computation.

Supply the original policy explicitly when it differs from defaults, for example matching `--max-candidates 28` or `--no-relation-checks` on both CLI calls. `--max-record-bytes` bounds replay-record file input. Duplicate fields and invalid numeric/JSON data are rejected. Source hashing uses package-relative filenames and file contents, without machine-specific paths.

A replay match establishes strict reproducibility of this run under the recorded implementation. It does not establish that the implementation is mathematically correct, remove a producer's trust assumptions, upgrade an interval into an exact distance, or certify unimplemented workflows. The standalone Lean witness checker is a separate facility; this interpreter does not invoke it implicitly.

## Independent inspection of saved evidence

```sh
qeclang run examples/programs/transport.json --inspect output/transport-run.json
```

`--replay` runs the producer again and compares the complete record. `--inspect`
reads a completed record and checks the predicates it can establish independently.
It checks the literal against the caller's program, validates canonical artifact
payloads and digests, follows each input and output binding, and checks each
conversion's physical-coordinate relationship. For a logical witness it checks
syndrome, dual pairing, weight, sector and source presentation. For a transported
witness it also checks the image of both operator and dual under the specified
site permutation. The witness checks use binary parity and support weight.
[Memory measurements](memory.md) also require decoder replay and
residual classification. The verifier's trusted base includes the relevant
Python arithmetic, admission routines and the supplied program.

An inspection of the Steane example returns two claims of X distance at most
three, one for each presentation. The producer's exact-distance report and the
completeness of the searched weight layers remain outside that verdict. Inspecting
a run from another runtime can verify those same mathematical predicates. This
says nothing about the origin of the file or how much work the producer performed.
The result lists the reported distance nodes separately from independently checked
claims. A distance-only or empty program can therefore yield no verified numerical
claims. The source and evidence digests in each claim allow a reader to select
precisely the object to which the result applies.

Inspection uses the reader's JSON, artifact, matrix-size, incidence-work, relation,
and certificate-count limits. Each unique artifact is imported once. A malformed
binding, a falsified certificate, or a refused check yields no scientific claims
from the run. The default mode requires a completed run. An explicit prefix policy can
verify earlier completed nodes. Strict replay remains available for recorded refusals. The CLI flag
`--no-relation-checks` controls producer execution/replay only; inspection always
checks the relevant relationships. A successful inspection gives no assurance
about producer-reported budgets, historical checks, or code equivalence beyond
the explicit relations in that program.

## Lifted-product programs

`lift.literal` admits a canonical `qeclang.construction.v1` seed record. Its
static type includes the unexpanded blocklength. `lift.parameters` takes this
value and an explicit backend, `max_steps`, and `record_operations`. The `crt`,
`polynomial`, `abelian`, and `mixed-abelian` backends retain their respective
coefficient-domain requirements. An unsupported or exhausted rank analysis
returns its status with no logical count. Candidate enumeration and symbolic
arithmetic use separate additive counters. Symbolic preflight, source hashing and
artifact serialization fall outside the arithmetic counter. The charge on a
refusal is the arithmetic work already accepted by the kernel's meter.

Only `lift.css` requests binary expansion. It estimates shape and payload before
allocating the packed representation. When enabled and within the reader's or
executor's limits, its relation checker reconstructs each expected physical
incidence directly from the two seed translations, including inverse shifts in
the adjoint blocks. Equal rank and blocklength alone would miss a misplaced shift.
The extra check has its own `lift_comparison_units` proxy.

`lift.cyclic_component` verifies the parent and component fingerprints, the
original exponents, the two seed origins, and the maximal common divisor
before returning the normalized lift. This check also runs with optional
relation checks disabled. Independent inspection reconstructs the component
and compares it with the returned artifact. It charges one relation check
and draws arithmetic work from `max_lift_comparison_units`. Its relation
record identifies the two constructions and the copy count. A certified
dimension on the child scales by that count and finite sector distances
carry over directly. [Direct-sum lowering and transport](../constructions/cyclic/direct_sum.md).

`lift.import_binomial_distance` accepts a
`qeclang.binomial_distance_certificate.v1` record for one cyclic factor and a
`qeclang.abelian_binomial_distance_certificate.v1` record for two or more
factors. Each binds to the exact input construction fingerprint. The checker
tests both basis vectors against every component congruence, verifies their
determinant and Gauss reduction, and computes the shortest Manhattan length
from the verified basis. For a product group it obtains the component count
independently as the gcd of the maximal minors of the group presentation
augmented by the two translation columns. For this
binary two-binomial family the resulting length gives both CSS sector distances.
The integer claim includes `n`, `k`, `rank_x`, `rank_z`, `d_x`, `d_z` and
`distance`. Execution performs these checks even with optional relation checks
disabled. The structural-distance artifact retains the certificate for replay.

Artifact decoding checks fixed-arity syntax and the reader's integer and
symbolic-site limits. Scientific inspection compares the artifact with its
import instruction, checks the arithmetic again on the input lift, and exposes
the instance predicate `structural_css_distance` on success. Each import uses
one reader certificate slot. Its arithmetic steps share the cumulative
`max_lift_comparison_units` allowance with lift-expansion comparisons. Program
integer limits apply during execution. Inspection uses the smaller integer
limit of its record and artifact policies. Packed-matrix budgets may be zero.
Evidence bundles can be published and retrieved with fresh inspection under
the receiving reader's limits.

For orders `[m1, ..., mr]`, program admission bounds the number of factors
(`max_group_factors`), each order (`max_cyclic_order`), their product
(`max_group_size`), and the symbolic blocklength (`max_symbolic_sites`).
The scalar blocklength is twice the product. The artifact reader sets its
own `max_lift_factors`, `max_lift_group_size` and `max_lift_sites` ceilings.
Archive readers can tighten the per-order bound through their program policy
as well. The two integer coordinates of a basis vector count steps along
the two translations and apply in every group factor.

```sh
mkdir -p output
qeclang run examples/programs/cyclic_rank.json > output/cyclic-run.json
qeclang run examples/programs/cyclic_rank.json --inspect output/cyclic-run.json
```

The example uses a shared cyclic group of order six, which has repeated roots
over GF(2). Its twelve physical qubits have X and Z check ranks five each, hence
two logical qubits. For `backend="polynomial"` with `record_operations=true`, the
scientific inspector can replay the supplied elementary operations on both
symbolic checks and verify their diagonal gcd rank contributions without binary
lowering or rank production. The checked claim applies to this finite construction.
An untraced rank computation can still finish exactly under the producer's
semantics. Inspection lists that result under `unverified_parameter_nodes`.
CRT/character component rank metadata alone is insufficient for independent
rank certification in this dialect. No automatic backend fallback occurs.

Rank replay shares the source seed interpretation, symbolic check construction
and polynomial arithmetic with the implementation. The verifier independently
checks the elementary operations, their resulting diagonals, and the gcd/rank
identities. An explicit `lift.css` edge exercises a separate direct physical
incidence check. Neither verification step establishes a distance or an
asymptotic family claim.

## Inspecting a completed prefix

A completed node can establish a claim even when a later node refuses to
allocate its output. Prefix inspection is opt-in. For example, this policy
admits the symbolic rank proof and refuses the binary expansion:

```sh
mkdir -p output
# Expected exit status 2. Keep the JSON refusal record.
qeclang run examples/programs/cyclic_rank.json --max-matrix-bits 1 > output/prefix.json
qeclang run examples/programs/cyclic_rank.json --inspect output/prefix.json --allow-prefix
```

`checked_prefix` identifies the checked nodes and reports the terminal operation
under `unverified_stop`. The verifier checks the prefix against the supplied
program and rejects spliced steps, extraneous artifacts and unavailable outputs.
It cannot establish why the producer stopped or how much work the producer spent.
The rank-evidence claim describes the finite lift even though the packed output
was never published. Without `--allow-prefix`, an incomplete run is unsupported
for scientific inspection.

## Reusing evidence after changing check generators

For each CSS sector, write S and T for the source and target check matrices.
The forward and reverse maps must satisfy `T = A S` and `S = B T` over GF(2).
Together these identities prove equality of the positive stabilizer groups on
the same physical coordinates. Physical syndromes satisfy `s_target = A s_source`
and `s_source = B s_target`. Redundant checks restrict possible syndromes, so
A and B need not be inverse on arbitrary bit strings. The checker requires the
original and rebound logical operator **and dual** to be identical physical
words, and validates both certificates against their own presentations.

Adding a redundant check can change the Tanner graph, decoder messages,
syndrome width, measurement schedule, and circuit fault propagation. The
workflow reuses the logical upper bound. Its verification does not transfer a
logical-error-rate measurement, a scheduling claim or an exact-distance label.
Import, row-map verification, and rebinding are mandatory under either optional
relation-check policy. The checker accounts for supplied map incidences under
`max_row_map_work`. Deriving coefficient maps with a linear solve is an explicit
host operation and lies outside the interpreter. See [archive reuse](archive/witness.md).

## Deriving exact distance claims from explicit premises

A raw search report remains a producer assertion to the reader. `css.exclude`
checks low weights using exact syndrome classes and explicit stabilizer
memberships. Requests through one or two use v1. Weight three uses the v2
column-triple criterion. Higher weights use the [v3 half-support proof](../analysis/distance/half_support.md).
A successful exclusion says that
all centralizing words through the requested weight are trivial. A verified
upper witness in the same sector and presentation establishes existence.
`css.combine_distance` intersects those two pieces of evidence. If the bounds
meet, the reader can independently issue an exact `sector_distance` claim.
`css.full_distance` takes the minimum of the two sector lower bounds and of the
two sector upper bounds, after both premises were checked on the same code.
Those endpoints can meet even if only one sector's distance is known exactly.

When only an upper witness is available, `css.witness_distance` checks the
operator and its separating dual. Their odd pairing proves the operator has
positive weight. A weight-one witness therefore establishes exact distance
one in its sector. For a heavier witness the lower bound is one. The inspector
records the witness digest as the premise and charges one certificate check.

The [Steane example](../../examples/programs/exact_steane.json) makes both
sector requests with zero enumeration allowance. Its raw distance outputs
provide upper witnesses. The separate exclusions provide the missing lower
premises. The inspector can certify physical distance three from the combined
results. The [32-qubit toric example](../../examples/programs/exact_toric_4.json)
uses the same operations with weight-three exclusions and weight-four upper
witnesses in both sectors. See [low-weight certificates](../analysis/distance/low_weight.md) for
the assumptions, degenerate cases and resource budgets.

## Transporting a checked finite distance interval

The [sparse branch certificate](../analysis/distance/syndrome_branch.md) is also an `exclusion`
artifact. Imported branch evidence and evidence from `css.exclude_sparse`
use the same interval joins and archive operations. The reader checks the
declared site permutations against the ordered source's X and Z row
multisets and regenerates coverage under its own work allowance.

`css.import_exclusion` takes a positive CSS presentation and a complete
low-weight exclusion record. Its optional `origin` names a bundle and node.
Import verifies the actual memberships against that source even if the program
requests no optional relation checks. Verification has its own work allowance,
so a program can admit an existing proof with zero producer steps and zero
basis-construction allowance.

`css.transport_distance` takes source and target CSS presentations and a checked
source `distance_claim`. It accepts an explicit qubit permutation or two-way
X/Z generator maps. Both are physical Hamming isometries in their declared
coordinates and preserve the relevant logical quotient. Consequently an
established interval retains the same endpoints on the target. A reader also
checks the source interval's premises; a pair of integers presented as an
input assertion cannot establish a distance. X, Z, and full Pauli scopes are
distinct. Neither a general quasi-isomorphism nor a decoder comparison supplies
this transport theorem.

The [distance reuse workflow](archive/distance.md) rebuilds source premises from
an archived sector or full-distance join. It allows a second process to verify
the transformed result without rerunning either distance enumeration or the
producer's low-weight proof construction. Origin metadata identifies where to
look for the evidence. Scientific inspection validates the supplied evidence
under the reader's own policy.
