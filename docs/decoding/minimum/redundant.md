# Proving a minimum with additional check equations

[Documentation](../../README.md) / [Decoding](../README.md) / [Minimum corrections](README.md)

The [original price test](correction.md) sometimes fails on a
minimum correction because the measured rows share too much support.
An XOR of existing checks supplies another valid equation. It requires
no new physical measurement. Its syndrome bit is the XOR of the
corresponding measured bits.

## A four-site example

For H with row masks 1, 11 and 12 and syndrome 1, the word with mask 3
has minimum weight two. Only the first row is violated. Every price
on that row is bounded by the capacity of site zero. Pricing these
rows alone therefore gives a lower bound of at most one. There is no
all-ones row combination.

Rows 0 and 1 sum to mask 10 with right-hand side one. The checks with
masks 1 and 10 have disjoint supports. Give each price one. The total
price is two, while each column carries at most one, proving the minimum.

```python
from qeclang.algebra import BinaryMatrix
from qeclang.decoding.redundant.certificate import check_redundant_minimum
from qeclang.decoding.redundant.producer import propose_redundant_minimum

matrix = BinaryMatrix((1, 11, 12), 4)
record = propose_redundant_minimum(matrix, 1, 3, pair_rows=1, max_entries=0)
assert record["combinations"] == [[0, 1]]
assert check_redundant_minimum(matrix, 1, record)
```

## Certify an archived correction

The following example uses A2 at trial 289 of the
[5% experiment](../../experiments/order_63/branch_results.md). Install the optional
numeric dependencies for LP proposals.

```sh
mkdir -p output
code=examples/constructions/generalized_bicycle_a2.json
s=0x126102028b09084d
e=0x404000040000000000009004000028
qeclang minimum-correction certify "$code" --component x --syndrome "$s" \
  --correction "$e" --pair-rows 32 > output/a2-minimum.json
qeclang minimum-correction check "$code" output/a2-minimum.json \
  --component x --syndrome "$s" --lean-project formal
```

The resulting claim is minimum X-component weight eight on the **original**
63 equations. Omit `--lean-project formal` to run only the exact Python
checker. To inspect the Lean input use `--emit-lean-source` instead.
The CLI first tries the original prices. Setting a positive
`--pair-rows` enables one additional attempt after an inconclusive
direct result. The Python function `propose_redundant_minimum` performs
only the additional attempt.

## Search and verification

For m checks of which v are violated, exactly v(m − v) pairs have
opposite syndrome bits. Only these yield a violated XOR. The
[producer](../../../src/qeclang/decoding/redundant/producer.py) checks this
count against `max_pairs` before traversal. A bounded heap keeps the
lightest distinct nonzero masks outside the measured row list. Ties
favor lexicographically earlier index pairs. The retained combinations
are sorted by their coefficient lists before expansion. The original
axis and bit caps also cover the expanded shape. LP allowances apply
to each proposal separately.

The [verifier](../../../src/qeclang/decoding/redundant/certificate.py) accepts
the original direct schema and `qeclang.redundant_minimum.v1`. The latter
binds the original ordered matrix fingerprint, external syndrome,
strictly ordered coefficient lists and an inner direct proof. Every
coefficient list contains at least two distinct increasing original row
indices. The verifier checks all sums, rejects duplicate or unviolated
rows, recomputes the extended syndrome and checks the inner certificate
against the resulting system. The default coefficient budget is 16,384
indices. Only positively priced auxiliary rows are retained. Any
parity witness is expanded onto the original rows before unused checks
are dropped.

The [Lean transfer theorem](../../../formal/QECLang/RedundantMinimum.lean)
shows that two words with the same original syndrome have equal
syndromes after appending arbitrary verified row combinations.
The checker recomputes the XORs, matches the entire extended matrix,
checks the original candidate syndrome and invokes the minimum checker
on the extension. Its conclusion quantifies over the original system.
The [negative controls](../../../formal/QECLang/RedundantFixtures.lean)
include an independent extra equation that would incorrectly exclude
a cheaper original solution. The theorem concerns the emitted typed
rows. Python input parsing and the translation remain trusted.

## Archived study

The [study driver](../../../scripts/branch_study/minima.py) rechecked all
1,095 successful binary packing searches from the four original
transcripts. A sector is counted each time it occurs, including a
minimum tied with the original OSD0 result. The study excludes sectors
where packing exhausted its budget, found no word through the radius
or was never invoked. It measures certification of existing answers.
It makes no new decoder performance claim.

For every word, try elementary integer prices, then enable the optional
LP on the same system. If needed, add up to 32, 128 and finally 1,024
light pairs, always starting again from the original equations.
Columns in the table count the first stage that produced a verified
certificate. The first 100 solved sectors of the distance-ten 7% case
informed this schedule.

| Code | p | Solved | Integer | Direct LP | 32 | 128 | 1,024 | Open |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| A2 | 0.05 | 150 | 86 | 51 | 10 | 3 | 0 | 0 |
| Distance ten | 0.05 | 154 | 75 | 64 | 6 | 5 | 1 | 3 |
| A2 | 0.07 | 389 | 194 | 157 | 24 | 14 | 0 | 0 |
| Distance ten | 0.07 | 402 | 201 | 174 | 18 | 8 | 1 | 0 |
| Total | | 1,095 | 556 | 446 | 58 | 30 | 2 | 3 |

The historical label `b4220f` does not resolve in the local Git history.
The archived record (SHA-256
`79b1139aaa6115289c97968b73e18f1582e15eafed225402a295fd30643f3dba`)
matches 12 source files and the package digest at
`c625b2bc7c636ea749e0e2b5359180261ee20aa6`. Multiple revisions match.
This identifies retrievable source content and leaves the execution
revision unknown.

In that run with SciPy 1.18.0, 1,002 answers had direct
certificates and 90 more admitted an extension. The 1,092 checked
records totalled 686,363 canonical JSON bytes. Compaction retained
1,682 additional rows, at most 59 per proof. Price proposals took
3.69 process CPU seconds, including compaction and internal checks.
Separate exact checking of the serialized records took 0.13 CPU seconds.
These costs exclude loading, replaying packing and the optional Lean
checks. The numerical backend can select different price assignments.

The first extended proof in each condition also passed Lean replay.
The trials were A2 X at 289 and 94 and distance-ten Z at 234 and X
at 20, in order of increasing noise for each code. The three
inconclusive examples were X at trials 108 and 1,379 and Z at trial
1,544. Each has a weight-nine search result. The study alone cannot
distinguish a limitation of the selected inequalities from a solver
refusal or a rounding loss.

The [pair and triple separation](price_separation.md) subsequently
identified an exact obstruction for all three remaining cases and
proved the three minima using additional triple equations.

Generate the original [branch transcripts](../../experiments/order_63/branch_protocol.md#controls-and-reproduction)
before running the comparison. The primary mode uses the checked
transcript identities and reruns packing, with no fresh sampling or BP
execution. The smoke option uses the separate eight-trial records.

```sh
export PYTHONPATH=src:scripts
run=output/branch-study
python -m branch_study.minima "$run.jsonl" "$run" > output/minima.json
```
