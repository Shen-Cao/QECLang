# Coverage pruning on archived BP stalls

[Documentation](../../README.md) / [Experiments](../README.md) / [Order 63](README.md)

The [coverage bound](../../decoding/branch.md#additional-coverage-bound)
cut the number of sector searches reaching a 1,024-node limit from
**1,030 to 179** on the [archived decoder study](branch_results.md).
It changed block failure to success on 363 of the 8,000 code and error
pairs. No previous success was lost in this sample.

This analysis reuses the original physical errors, BP terminations and OSD0
decisions. A subset of the 7% stalls informed the new bound. These
counts characterize the saved cohort. They supply no fresh estimate of
generalization to new errors.

## Search outcomes

Both policies use the same checks, syndrome, weight limit nine, node
limit 1,024 and tie order. Each completed solution must pass the
original syndrome equations. All 1,400 previously completed solves
preserved their status and their exact correction when one existed.
The remaining 1,030 searches divide as follows.

| Code | p | Original cutoffs | Now found | Now excluded through nine | Still cut off |
|---|---:|---:|---:|---:|---:|
| A2 | 0.05 | 96 | 55 | 19 | 22 |
| Distance ten | 0.05 | 96 | 64 | 21 | 11 |
| A2 | 0.07 | 405 | 209 | 121 | 75 |
| Distance ten | 0.07 | 433 | 249 | 113 | 71 |

Each newly found minimum is compared with OSD0. The policy replaces
the original decision only on strict weight improvement. For each block,
both residual components must be stabilizers. One block can contain
two stalled sectors. The following rows each contain 2,000 blocks.

| Code | p | Packing failures | Coverage failures | Changed corrections | Gained | Lost |
|---|---:|---:|---:|---:|---:|---:|
| A2 | 0.05 | 116 | 79 | 50 | 37 | 0 |
| Distance ten | 0.05 | 117 | 74 | 57 | 43 | 0 |
| A2 | 0.07 | 476 | 349 | 187 | 127 | 0 |
| Distance ten | 0.07 | 497 | 341 | 222 | 156 | 0 |

Preserving all completed answers is a property of the search. A
regression in logical recovery remains possible when a previous cutoff
is resolved. In particular, lower Hamming weight can change the logical
class of an otherwise valid correction.

## Work and cost

Across 2,430 stalled sectors, visited supports decreased from 1,574,655
to 611,299. A trajectory can spend fewer visits but more CPU time
because it computes row prices and checks each candidate's coverage.
The packed payload estimate rises from 19,726 to 22,309 bits per sector.
The comparison admits 100,000 bits for each policy, leaving both
payloads feasible.

| Code | p | Packing nodes | Coverage nodes | Packing CPU s | Coverage CPU s |
|---|---:|---:|---:|---:|---:|
| A2 | 0.05 | 151,608 | 62,337 | 0.806 | 0.826 |
| Distance ten | 0.05 | 153,070 | 54,925 | 0.831 | 0.753 |
| A2 | 0.07 | 624,328 | 244,787 | 3.553 | 3.490 |
| Distance ten | 0.07 | 645,649 | 249,250 | 3.712 | 3.578 |

The [driver](../../../scripts/branch_study/coverage.py) alternates which
policy goes first on successive stalls and measures process CPU time
inside each binary decode call. Three passes at `cfb48f3` reproduced
identical results after removing timings. The table gives medians by
condition. The median of the three **whole-pass** sums was 8.90 seconds
for packing and 8.65 for coverage. Setup, checks of recorded trials,
residual classification, BP and OSD0 are outside these timers.
The modest timing difference does not establish a universal speedup.

## A changed recovery

At seed 4021033, trial index 8 on the distance-ten code has X weight
nine, Z weight eight and Pauli weight twelve. BP converges for Z and
uses OSD0 for X. The original bounded search stops early, retaining a
correction with a weight-20 X logical residual. A closed Z word
`0x8b2b7f5bb20bb` intersects it on five sites.

```sh
code=examples/constructions/cyclic_126_30_10.json
qeclang decode-syndrome "$code" --sx 0x25947d1070b02c66 --sz 0x2b221c3f04cc08e1 \
  --max-weight 9 --max-nodes 1024 --bound coverage
```

Coverage finds the original X error in 660 visits. Using
`--bound packing --max-nodes 10000` reaches the same word in 6,180
visits. The [regression test](../../../tests/test_branch_coverage.py)
regenerates the original Pauli from the seed and checks the logical
witness and the changed recovery.

## Reproduction

First generate the [paired study transcripts](branch_protocol.md#controls-and-reproduction).
The primary comparison requires the four exact transcript hashes from
the protocol at `e787f9a`. All files are generated locally. Replaying
the original study separately checks the upstream decoder decisions.

```sh
set -eu
mkdir -p output
export PYTHONPATH=src:scripts
run=output/branch-study
test -s "$run.jsonl"
for code in target a2; do
  for seed in 4021031 4021033; do
    test -s "$run/$code-$seed.jsonl"
  done
done
python -m branch_study --inspect --output-dir "$run" > "$run-replay.jsonl"
python -m branch_study.coverage "$run.jsonl" "$run" > output/coverage.json
```

Require a valid upstream campaign and downstream `status = checked`.
The offline comparison regenerates the physical errors, checks both
stored recoveries, reproduces each recorded packing solve and compares
the coverage solve. It uses the stored BP decisions for the primary
analysis. For the disjoint eight-shot controls use `--smoke` throughout.
That mode also recomputes BP and OSD0 inside the comparison.

For a short control, use a new output location separate from the primary data.

```sh
set -eu
mkdir -p output
export PYTHONPATH=src:scripts
base=output/branch-smoke
test ! -e "$base"
python -m branch_study --smoke --output-dir "$base" > "$base.jsonl"
python -m branch_study --smoke --inspect --output-dir "$base" > "$base-replay.jsonl"
python -m branch_study.coverage "$base.jsonl" "$base" --smoke > "$base-coverage.json"
```

## Recount the primary transitions

Run with assertions enabled after the full commands, using one matching
campaign and coverage result at a time. Count actual sector searches.
The four transcript digests below also appear in the
[coverage driver](../../../scripts/branch_study/coverage.py). The original
campaign SHA-256 was
`f4a9e1bf17c3b06b408eabebe58ac43128ef8b45f94f414749962bc688fe93a7`.
New timings can change the campaign digest. Each comparison must name
the exact campaign it used.

```sh
python -IBS - <<'PY'
from collections import Counter
from hashlib import sha256
from pathlib import Path
import json

base = Path("output/branch-study")
raw = base.with_suffix(".jsonl").read_bytes()
protocol, *files, end = map(json.loads, raw.splitlines())
assert protocol["schema"] == "qeclang.bp_branch_study.v1" and protocol["kind"] == "protocol"
assert protocol["mode"] == "held_out" and protocol["trials"] == 2000
assert end["kind"] == "summary" and end["valid_campaign"] is True
pins = {
    "a2-4021031": "865cd6d6be0b1e650556a15201a54428ee9cb9f786a30097eb8f1d69d05e4d6e",
    "target-4021031": "cfb71e83d86a26747bf75f2091c25143f1860eb797623c964a2f9a6cda6db80c",
    "a2-4021033": "31a6613e935b68ba5bea4bfa9c77d1bf6baf93ed8c91a833ea9fd7adeafcbdec",
    "target-4021033": "05ea447eb679fa47e5f7a0a3c229b63768dc46bad0eacca9ff8d52e2547e2715",
}
expected = [(55,19,22), (64,21,11), (209,121,75), (249,113,71)]
def key(row):
    assert row["p"] == {4021031: 0.05, 4021033: 0.07}[row["seed"]]
    return f"{row['case']}-{row['seed']}"

states = ("found", "weight_limit", "budget_exhausted")
axes = ("x", "z")
stops, original = {}, {}
for row in files:
    assert row["kind"] == "condition" and row["mode"] == protocol["mode"]
    name = key(row)
    assert name not in stops and row["file"] == name + ".jsonl"
    data = (base / row["file"]).read_bytes()
    assert len(data) == row["bytes"] and sha256(data).hexdigest() == row["sha256"] == pins[name]
    shots = data.splitlines()
    assert len(shots) == 2000
    counts = original[name] = {a: Counter() for a in axes}
    for shot in shots:
        sectors = json.loads(shot)["sectors"]
        assert sectors.keys() == counts.keys()
        for a, sector in sectors.items():
            if sector["search"] is not None:
                status = sector["search"]["status"]
                assert status in states
                counts[a][status] += 1
    stops[name] = sum(c["budget_exhausted"] for c in counts.values())
assert [stops[n] for n in pins] == [96, 96, 405, 433] and len(stops) == 4
report = json.loads(Path("output/coverage.json").read_bytes())
assert report["schema"] == "qeclang.branch_coverage_study.v1"
assert report["mode"] == protocol["mode"]
assert report["status"] == "checked" and report["campaign_sha256"] == sha256(raw).hexdigest()

def checked_matrix(record):
    matrix = record["transitions"]
    assert set(matrix) == set(states)
    for k in states:
        assert set(matrix[k]) == set(states)
        assert all(type(v) is int and v >= 0 for v in matrix[k].values())
        assert type(record["packing"][k]) is type(record["coverage"][k]) is int
        assert record["packing"][k] == sum(matrix[k].values())
        assert record["coverage"][k] == sum(matrix[j][k] for j in states)
    return matrix

total = Counter()
for row in report["conditions"]:
    name = key(row)
    assert row["trials"] == 2000 and row["sha256"] == pins[name]
    matrix = checked_matrix(row)
    assert set(row["sectors"]) == set(axes)
    parts = {a: checked_matrix(row["sectors"][a]) for a in axes}
    for k in states:
        for a in axes:
            assert sum(parts[a][k].values()) == original[name][a][k]
        for j in states:
            assert matrix[k][j] == sum(parts[a][k][j] for a in axes)
    t = matrix["budget_exhausted"]
    assert stops.pop(name) == row["packing"]["budget_exhausted"] == sum(t.values())
    assert row["coverage"]["budget_exhausted"] == t["budget_exhausted"]
    assert (t["found"], t["weight_limit"], t["budget_exhausted"]) == expected[list(pins).index(name)]
    total.update(t)
assert not stops and total == dict(found=577, weight_limit=274, budget_exhausted=179)
resolved = total["found"] + total["weight_limit"]
assert sum(total.values()) == 1030 and resolved == 851
print(total, resolved)
PY
```

Three local outputs from `cfb48f3` each give 851 resolved searches
(577 found and 274 excluded through nine) and 179 still cut off. They
revisit the same 1,030 searches. The check binds each sector's packing
counts to the transcript, checks both margins of each transition table
and sums X and Z cell by cell. It does not replay the decoder or verify
each proof.
