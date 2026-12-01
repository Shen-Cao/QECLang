# Sparse syndrome branching: fixed audit protocol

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
