# Sparse syndrome branching: fixed audit protocol

[Documentation](../../README.md) / [Analysis](../README.md) / [Distance](README.md)

The `syndrome_branch` method searches bounded supports using violated parity checks, rather than enumerating every support of a given weight. A zero-syndrome leaf is accepted as trivial only with an explicit stabilizer membership proof. Supplied site permutations must preserve both X/Z generator multisets before their orbits may reduce the root set. An incomplete traversal supplies no global exclusion claim.

## Protocol

The fixed campaign uses the same published bicycle presentations as [the preceding audit](published_bicycle.md), with generic X-left/Z-right regional upper witnesses and no foreign distance calls. The requested global predicates and shared producer ceilings are:

| Job | Exclude through | Verified translations | Producer step ceiling |
|---|---:|---|---:|
| BB72 symmetry control | 5 | No | 50,000,000 |
| BB72 translation case | 5 | Yes | 50,000,000 |
| BB90 target | 9 | Yes | 50,000,000 |
| BB144 target | 11 | Yes | 50,000,000 |
| BB72 forced refusal | 5 | Yes | 0 |
| BB288 short pilot | 15 | Yes | 250,000 |
| BB288 second pilot | 15 | Yes | 1,000,000 |

The two BB288 pilots are resource observations, not repeated performance measurements or an exact-distance claim. A separately supervised through-17 stretch has its own explicit larger budgets; it must not be inferred from either pilot. Cases, depths, and the ordinary ceilings are fixed before the campaign outcomes are inspected.

Producer and native-checker calls are timed separately inside isolated child processes. Producer `nodes` is a historical visited-support count; the independent reader reports its own `steps`, not a reader-node count. An excluded record's membership count measures distinct zero-syndrome stabilizer operators, not every leaf encounter. Refused records do not release partial memberships.

Only completed independent checks may establish a global lower bound. The regional upper search, publication metadata, a partial traversal, or a producer counter cannot replace that evidence. Exceptions, timeouts, bound intervals, and refusals remain in the output.

## Coverage argument and reproduction

For a nonzero partial syndrome, every completion must add a site from each violated check. Branching on the violated row with the fewest eligible sites therefore covers every completion; earlier choices are blocked to partition the cases. Capacity and disjoint-neighborhood lower bounds can close infeasible branches. A minimum nontrivial logical cannot contain a nonempty stabilizer support: removing it leaves a smaller nontrivial logical. This justifies closing a zero-syndrome stabilizer leaf without searching its extensions.

Checked translation generators preserve the complete X/Z row multisets and Hamming weight. Their site orbits reduce roots to the two physical blocks; earlier entire orbits are blocked. Both production and independent reading validate these permutations. The reader regenerates the coverage and checks explicit generator sums, without trusting producer node counts or assuming that a partial traversal covered a weight layer.

```sh
mkdir -p output/branch
python scripts/benchmark_branch_distance.py > output/branch/campaign.jsonl
```

`--phase base` or `--phase pilots` selects a predetermined subset. Ordinary jobs run sequentially in child processes with a 55-second wall cap. The native proof payload cap is 64,000,000 proxy bits with 1,000,000 coefficient/permutation indices. Execution and inspection have separate cumulative verification limits of 200,000,000 and 100,000,000 units. Rank and regional-upper policies are retained from the published-code audit. All policies, calls, failures, and source hashes are recorded; a killed worker has unknown aggregate work rather than an invented zero.

## Ordinary results and refusals

The accepted campaign used package `64543a0`, source hash `1e7b3cf14b0ef43ca0609cee878ba5904baf2eaa46b46c9daf1553ded0c834cf`, and driver hash `1d4fb24ce1dc2bd8b033d2da8b57090ff01e8740665abdc56645b8e639626298`. Both X/Z sector claims and their full Pauli claim closed at the distances below.

| Case | Checked d | Producer nodes X / Z | Distinct stabilizer leaves X / Z | Total producer steps | Total reader steps | Producer / reader ms |
|---|---:|---:|---:|---:|---:|---:|
| BB72, no symmetry | 6 | 339 / 355 | 0 / 0 | 14,361 | 56,130 | 3.28 / 10.04 |
| BB72, translations | 6 | 33 / 25 | 0 / 0 | 6,537 | 33,606 | 2.63 / 8.69 |
| BB90, translations | 10 | 4,853 / 4,966 | 3 / 3 | 188,266 | 579,453 | 39.15 / 126.98 |
| BB144, translations | 12 | 22,443 / 24,689 | 33 / 33 | 1,168,380 | 3,529,782 | 233.60 / 676.02 |

Producer totals cover two calls. Reader totals cover six actual checker invocations: each sector's proof is checked during import, bound combination, and independent inspection. The timing wrappers measure the native calls separately, excluding process startup, regional searches, rank preparation, workflow serialization, and other orchestration. These are single-run observations, not timing guarantees or a comparison of equal numbers of calls. No reader-node count is inferred from the producer's history.

The zero-step BB72 control retained only \([1,6]\). The BB288 through-15 pilots spent 250,000 and 1,000,000 producer units, recording 6,993 and 28,658 visited supports respectively before refusal. The first sector consumed the shared allowance, leaving zero for the second. Both retained \([1,18]\); no partial stabilizer list or global exclusion escaped the refusal. They did not predict or prove the outcome of the separately budgeted full stretch below.

The checks use exact Python arithmetic and a proved mathematical coverage argument; this implementation is not a Lean-kernel theorem. Verified code-distance statements do not imply circuit distance, a threshold, or general tractability of code-distance computation.

## Full 288-qubit proof

At package commit `64543a0`, the following independent, single-process
stretch run established **`[[288,12,18]]`**. The two check ranks are 138.
Regional searches supplied weight-18 X and Z witnesses. For each sector,
the independent reader verified all branches through weight 17 and every
stabilizer membership needed to close them.

```sh
mkdir -p output/branch
qeclang catalog bb audit bb_288 --use-translations --exclusion-method syndrome_branch \
  --exclusion-through 17 --max-exclusion-steps 1000000000 \
  --max-execution-verify-steps 3000000000 --max-reader-verify-steps 1500000000 \
  --max-exclusion-bits 64000000 --max-exclusion-indices 500000 \
  > output/branch/full-bb288.json
```

| Sector | Producer nodes | Producer work units | Distinct stabilizer leaves | Generator references |
|---|---:|---:|---:|---:|
| X | 5,305,681 | 201,972,423 | 2,076 | 30,552 |
| Z | 5,235,302 | 199,765,380 | 2,058 | 14,424 |

The workflow spent 798,826,298 verification units checking the imported
evidence and the interval joins. Standalone inspection spent 399,413,149.
The saved audit occupies 2,592,544 bytes and includes the program, run,
and inspection. To check it again, extract `assessment.program` and
`assessment.run` as JSON and run `qeclang run PROGRAM --inspect RUN`
with the reader's work, matrix-bit, and coefficient-index limits.
