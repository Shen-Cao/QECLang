# Checking a backend result on a small CSS code

[Documentation](../README.md) / [Workflows](README.md)

Use `qeclang.evidence` to answer two questions. Which ordered code did the
host ask about? Which claims can a reader establish from that code and the
returned evidence? Keep the host request separately and rerun the reader
whenever you need a verdict.

## Check the Steane code

Run this example from the repository root with the core package installed.
It uses only the Python standard library and QECLang.

```sh
python - <<'PY'
from qeclang.evidence import canonical_bytes, digest, inspect, make_request, produce

css = {"n": 7, "hx": [85, 102, 120], "hz": [85, 102, 120]}
source = digest({"model": "positive CSS", "sample": "Steane"})
request = make_request(css, source=source, node="code", through=2, candidates=56)
pinned = canonical_bytes(request)
record = produce(pinned)
report = inspect(pinned, canonical_bytes(record), max_work=255)
assert report["status"] == "checked"
facts = {p["predicate"]: p["value"] for p in report["predicates"]}
assert facts["rank"] == {"x": 3, "z": 3} and facts["k"] == 1
assert facts["x"] == facts["z"] == facts["full"] == {"lower": 3, "upper": 3, "exact": 3}

# Remove one layer and recompute the artifact digest to exercise the math checks.
record["artifact"]["proofs"]["x"]["layers"].pop()
record["edge"][1] = digest(record["artifact"])
partial = inspect(pinned, record)
assert partial["status"] == "partial"
remaining = {p["predicate"]: p["value"] for p in partial["predicates"]}
assert remaining["x"] == remaining["full"] == {"upper": 3}
assert remaining["z"]["exact"] == 3
PY
```

Each sector has 7 weight-one and 21 weight-two candidates. The reader
checks both layers and verifies an odd-paired logical witness of weight
three. Deleting the last X layer loses the X and full lower bounds even
when the producer still reports exact distance three.

## Pin the input and the question

The closed `qeclang.backend.request.v1` object has these fields.

| Field | Meaning |
| --- | --- |
| `schema`, `source`, `node` | Version and two nonblank host identifiers. Use a source identifier that distinguishes models and samples. |
| `input`, `expected` | Ordered positive binary CSS and its lowercase SHA-256 digest. |
| `metric`, `sector` | Physical `hamming` weight, with scope `x`, `z` or `both`. |
| `permutation` or `row_maps` | Exactly one requested generator relation, defaulting to the identity permutation. |
| `required`, `policy` | Unique checks and the acceptance rule. Rank and relation are always checked. Add `upper` or `lower` to require that finite bound in every requested sector. Default `bounds` allows incomplete evidence. `exact` requires a finite exact distance in every requested sector. |
| `limits` | Producer reservations and deadline, described below. |

The input is exactly `{n, hx, hz}`. Each list contains nonnegative integer
rows. Bit i denotes physical column i. For example, 85 has support
`[0, 2, 4, 6]`. Keep the X and Z assignments, row order, duplicate and zero
rows and the explicit width, including width zero and empty lists. Every
generator has positive sign. The reference implementation admits 0 to 12
qubits and up to 64 rows per sector per presentation.

A permutation gives two lists `x` and `z`. Target row j is source row
`order[j]` in that sector. The reader checks a bijection and inverts it
to compare all source rows. More generally, `row_maps` supplies
`x_forward`, `x_reverse`, `z_forward` and `z_reverse`. Each destination
row lists strictly increasing source indices to XOR. Forward maps build
the target and reverse maps must recover the original rows. The four
maps together may reference at most 2,048 indices. The reader uses the
[bidirectional generator checks](distance.md#reusing-evidence-after-changing-check-generators).
Physical sites stay fixed. Changing generators can change syndrome
coordinates, decoder behavior and measurements.

`make_request` constructs a validated copy. `preflight` accepts a Python
JSON object, JSON text or UTF-8 bytes and checks the request before
search. Malformed requests raise `ValueError`.

For Python objects the API copies plain dictionaries and lists under
depth and item limits, sharing only immutable scalar values. The reader
and producer validate, hash and use the same private data throughout a
call. Changes to the caller's containers after capture cannot alter a
verdict or a reservation. While capture is in progress a concurrent edit
can cause rejection or yield a mix of old and new fields. The captured
data must still pass all checks. To pin one specific revision across
calls, serialize under exclusive access and keep the immutable bytes.
Supply raw text or bytes
when checking externally supplied JSON so duplicate keys remain detectable.
Unknown fields and versions, nonfinite numbers, invalid integers including
booleans, mismatched presentation digests and oversized declarations fail
admission. The limits per object are 65,536 bytes, 4,096 items including
keys, nesting depth 12, 256 characters per string and 64 bits per integer.

`canonical_bytes` takes decoded data and emits ASCII JSON with sorted keys,
preserved array order, ASCII escapes, compact separators and no newline.
`digest` applies SHA-256 to those bytes. The record binds the entire request,
including source, node, ordered representation, policy and budgets.
Digests detect substitutions against a pinned input. They provide no
authentication of the author or the history of a measurement.

## Separate execution from inspection

`produce(request)` returns a `qeclang.backend.record.v1` object.

- `request` is the host request digest. `status` describes execution.
  `producer` gives name, version, environment, method, cutoff and a cache
  flag. `assumptions` fixes `positive_binary_css` and `column_i_is_bit_i`.
- `artifact` contains the request digest as `origin`, the ordered `target`,
  the requested relation and `proofs` keyed by sector. `edge` is the ordered
  pair of input and artifact digests. A proof repeats its `origin` and
  `sector`, gives `layers` and can include a complete `word`, `dual`,
  `weight` triple. Layer entries are candidate counts starting at weight one.
- `reported` can carry rank, k and distance triples (`lower`, `upper`,
  `exact`, with null for unknown values). Its `assurance` is one of
  `producer_computed`, `observed`, `hint` or `estimate`. A cached scalar or
  producer exact value supplies no independent predicate. A late timeout
  can leave completed sectors or even a full exact value in `reported`.

`inspect(request, record, max_work=...)` creates a fresh
`qeclang.backend.inspection.v1`. Read the issued `predicates`, each with
a value and assurance. The reader assigns `relation_checked` to
`row_permutation` or `row_equivalence` and `independently_checked` to
mathematical results. `verified` lists premises. `trusted` identifies the
host request, JSON admission, hashing and reader implementations.
`unchecked` includes provenance, producer claims and any evidence gaps.
After envelope admission, `request` and `record` identify the checked
objects and `execution` preserves the producer status. A saved inspection
cannot serve as a record. Even a `checked` inspection can disagree with
`reported`.

Envelope admission checks that the target width equals the input width
and that each target row count matches its permutation or forward map.
A mismatch gives `verification_failed` before charging reader work,
constructing matrices or returning a producer failure. The generator
identities themselves are checked under the reader's work allowance.

The producer enumerates stabilizer spans and searches combinations by
weight. The reader checks commutation and uses separate GF(2) elimination
to derive both ranks and `k = n - rank(hx) - rank(hz)`. For X it checks
that the word commutes with Z rows, its dual commutes with X rows, the
pairing is odd and the physical weight matches. Z reverses the checks.
This establishes an upper bound.

For a lower bound the reader requires all layer sizes through the cutoff,
stopping at one less than a verified witness weight if smaller. It scans
binary masks independently and verifies that every commuting word in those
layers lies in the stabilizer span. This also works for a proof containing
only layers. An exclusion through t gives a lower bound of t + 1. Matching
bounds give an exact value. With `both`, either sector supplies a full upper
bound, and both lower bounds are needed for the full lower bound. Take the
minimum on each side. At k zero a completed run can establish
`no_logicals`. A request requiring finite distance then fails.

## Budget and failure rules

Let s count requested sectors and w be `through` (default n, range 0 to n).
Reserve `candidates` for s times the sum of the binomial counts at weights
1 through w. Separately reserve `witness_candidates` for s times
`2**n - 1` dual candidates and, when w is below n, as many again for a
representative scan. Both reservations default to 100,000, also their
maximum. Insufficient reservations fail before constructing spans.
`milliseconds` defaults to 60,000 and ranges from 0 to 60,000. The deadline
is cooperative. The first deadline check precedes the producer's
mathematical rejection of invalid CSS. At zero milliseconds even a
noncommuting input can yield `timeout`. With sufficient reader work,
the independent commutation check still rejects that input.
Spans can contain up to 4,096 words.

The reader sets its own `max_work` from 0 to 100,000 (default 100,000).
One unit covers bounded fixed checks. Each nonempty exclusion scan costs
`2**n - 1` additional units, charged before scanning. These are logical
work units. Byte limits apply separately and exclude Python allocation
overhead. The interface provides no process isolation.

| Condition | Reader outcome |
| --- | --- |
| Completed and supported | `checked` for verified results, possibly an interval. Missing layers or mismatched layer counts under the default policy yield `partial` and lose the affected lower bound. |
| Producer `timeout` or `budget_exhausted` | At most verified witness upper bounds. Never infer exclusion or absence of logicals. |
| Producer `invalid_input`, `unsupported`, `dependency_missing`, `version_mismatch`, `backend_error`, `evidence_unavailable` or `verification_failed` | Preserve the failure and issue no predicates. |
| Reader work exhausted | `budget_exhausted` with no predicates, even if the first sector succeeded. |
| Wrong binding, invalid pair, false complete exclusion or unmet required check | `verification_failed` with no predicates. |

This protocol is separate from [workflow execution and replay](execution.md).
It adds no program operations and leaves the [v1 Steane program](../../examples/programs/exact_steane.json)
and workflow artifact formats unchanged. It covers small exact CSS checks
only. Decoder performance is outside its scope.

## Steane observations and proofs

The [isolated qldpc comparison](../analysis/catalog/qldpc_050.md) includes
a small portable profile, `qeclang.qldpc.steane.v1`. Export a package
with the matching release installed. Use a separate environment for each
of 0.4.1 and 0.5.0.

```python
from pathlib import Path
from qeclang.evidence import canonical_bytes
from qeclang.interop.qldpc_evidence import export_steane

package = export_steane("S2", version="0.5.0")
Path("steane.json").write_bytes(canonical_bytes(package))
```

Read the package with the standard library and QECLang alone. Supply the
expected stage and version independently. The reader regenerates the
ordered host requests and inspects each record under one shared budget.

```python
from pathlib import Path
from qeclang.interop.qldpc_evidence import read_steane

result = read_steane(Path("steane.json").read_bytes(),
                     stage="S2", version="0.5.0", max_work=257)
assert result["status"] == "checked"
assert result["predicates"]["full"]["exact"] == 3
```

| Stage | Reported scalar | Independently checked distance |
| --- | --- | --- |
| S0 | X = 3 | None. The scalar node has no proof. |
| S1 | X = 3 | X in [1, 3] from a logical and dual both supported on sites 0, 1, 2 |
| S2 | X = 3 and Z = 3 | X, Z and full code in [3, 3] after excluding weights one and two in both sectors |

All three bind the same X request. Each scalar node stores its own call,
request and record. The call carries the foreign combination budget.
The scalar node performs no local witness search. Its exclusion limits
are zero (`through=0`, `candidates=0`). The separate B0 witness allowance
remains 100,000 candidates, with a preflight minimum of 254 for Steane.
Invoking the reference producer separately can find a witness under that
request. The reader rejects substituting such a record for the scalar.
S1 and S2 add a separate reference record. S2 asks that
record to check both sectors. Its full distance follows from the local
bounds. The reader never authenticates the foreign execution trace.

Read `reported` separately from `predicates`. A missing final exclusion
layer can leave a verified upper bound and a `partial` result. A damaged
binding or missing dual yields no predicates. When a scalar lies outside
verified bounds, `quarantined` retains both sides for diagnosis in
`reported` and `independent_bounds`, with no issued distance. The offline
reader rejects extra fields, including saved verdicts.
