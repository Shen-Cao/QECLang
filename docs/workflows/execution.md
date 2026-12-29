# Run records, replay and inspection

[Documentation](../README.md) / [Workflows](README.md)

Use **replay** to ask whether the same implementation reproduces the run.
Use **inspection** to ask which claims the saved evidence establishes.
A reader can also inspect a [completed prefix](#inspecting-a-completed-prefix)
of an interrupted program.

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
| `lift` | `qeclang.construction.v1` with ordered seeds |
| `parameters` | `qeclang.workflow.parameters.v1` with the source fingerprint, backend, ranks, status and available evidence |
| `structural_distance` | [Binomial distance certificate](lifted.md) for a cyclic or product group |
| `cyclic_chart` | [Polynomial quotient certificate](../constructions/cyclic/coordinates.md) for both sectors |
| `cyclic_distance_claim` | `qeclang.cyclic_distance_claim.v1` with dimensions and a code-wide distance conclusion |
| `exclusion` | Low-weight record (v1–v3) or sparse syndrome-branch record |
| `distance_claim` | [Checked finite interval](distance.md) in one or both CSS sectors |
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

Supply the original policy explicitly when it differs from defaults, for example matching `--max-candidates 28` or `--no-relation-checks` on both CLI calls. Duplicate fields and invalid numeric/JSON data are rejected. Source hashing uses package-relative filenames and file contents, without machine-specific paths.

For both `--replay` and `--inspect`, `--max-record-bytes` accepts any nonnegative
integer, including values larger than 64 bits. The reader buffers the actual
record in chunks of at most 64 KiB without reserving the full cap. A file
exactly at the cap passes the size check. The first excess byte produces
`qeclang.error.v1` with status `budget_exhausted` and exit code 2.

A replay match establishes strict reproducibility of this run under the recorded implementation. It does not establish that the implementation is mathematically correct, remove a producer's trust assumptions, upgrade an interval into an exact distance, or certify unimplemented workflows. The standalone Lean witness checker is a separate facility; this interpreter does not invoke it implicitly.

## Independent inspection of saved evidence

```sh
mkdir -p output
qeclang run examples/programs/transport.json > output/transport-run.json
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

An inspection of this transport example returns two claims of X distance at most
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
