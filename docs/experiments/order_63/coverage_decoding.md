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
export PYTHONPATH=src:scripts
run=output/branch-study
python -m branch_study --inspect --output-dir "$run" > "$run-replay.jsonl"
python -m branch_study.coverage "$run.jsonl" "$run" > output/coverage.json
```

Require a valid upstream campaign and downstream `status = checked`.
The offline comparison regenerates the physical errors, checks both
stored recoveries, reproduces each recorded packing solve and compares
the coverage solve. It uses the stored BP decisions for the primary
analysis. For the disjoint eight-shot controls use `--smoke` throughout.
That mode also recomputes BP and OSD0 inside the comparison.
