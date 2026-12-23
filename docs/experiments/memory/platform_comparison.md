# Compare the same memory task in synthetic slots

[Documentation](../../README.md) / [Experiments](../README.md) / [Memory](README.md)

How much of a serial memory program is spent on gates, routing and
waiting? Compare the [static grid](static_layouts.md) and the
[zoned atom array](zoned_layouts.md) at a common ideal boundary. The
grid exchanges quantum states between neighbours. The array shuttles
one atom at a time and returns each operand after use. The two array
rates change only the charge for loaded flight.

This is a **D1 structural comparison**. Every entry below is in
dimensionless slots. The [sequential source](sequential_evidence.md)
supplies the ordered circuit, positive known state, logical frame and
measurement definitions. Its channels are removed for this task. The
[decoder samples](statistical_evidence.md) have no role in selecting
a route or pricing a new fault location.

## What counts as the same task?

Hold the code, full logical frame, X or Z basis, round count, check order
and sequential schedule S fixed across assignments. One service reads
the entire selected basis destructively after three rounds. The
[order-63 inputs](../order_63/ordered_evidence.md) have 126 data sites,
126 ancillas and 63 original rows per sector. Target serves 30 logical
qubits and A2 serves 28. Each code has its own comparison. Equal service
of a subset of 28 logical qubits would require new input and disposal
rules. There is no preparation circuit, final grid permutation reversal
or next block in this task.

The initial state is given at zero setup cost. Wire q starts on storage
site (q + seed) mod 252, data first, then X and Z ancillas. The grid
has 256 installed sites and the zoned array has 256 storage traps, four
gate traps and one imaging trap. Both reserve 252 qubits throughout.
On the grid a fixed direct star would need ten neighbours where at most
four are available. This obstruction applies only to the direct star.

The grid candidate walks the control toward the target, horizontal
first except at the last-row holes. It retains the new placement. The
zoned candidate uses the gate pair with least total horizontal travel
to its endpoints, breaking ties to the left. Each atom travels just off
its home column, right unless that equals the work column. Each zoned
round begins with R before any movement. Each round and the terminal
block end with M followed by exactly one return. Both families write
cells in reverse order. External programs admitted by the individual
readers can fall outside these two families.

For each code, basis and assignment, check all four candidates first.
Minimize extraction slots, then expanded CX, then position in the seed
list 31, 37, 41, 43. Compiler time and logical errors never break ties.
Inspect rows at equal seed to hold even the initial placement fixed.

## Reconcile the clocks

* R, H, CX and M cost 1, 1, 2 and 3 slots. Each grid SWAP costs three
  CX or six slots. The zoned CX macro includes H on its target, CZ and
  H on the target within two slots. Count only explicit H outside the
  macro. A coordinate exchange with a vacancy incurs transport alone.
* Each loaded MOVE costs two handoff slots plus 2ρ times the sum over
  the four legs of length in µm divided by 12 and rounded **up per leg**.
  The [geometry and corridors](zoned_layouts.md#physical-and-timing-rules)
  are fixed. The assignments use ρ = 1 and 10. In particular ρ does
  not multiply the handoffs.
* A cycle spans first reset to last ancilla M end. Add inter-round gaps
  once. The grid waits two slots for the record. On the array the return
  covers that latency. Extraction stops at the final ancilla M end.
  Idle site-slots count reserved qubits during extraction minus active
  qubit-slots. A MOVE activates one qubit while locking two endpoints.
* Readout includes the last ancilla return, terminal data gates (H then
  M for X, M for Z), data flights and returns. The grid starts immediately
  at the extraction cut. The last measurement result is available two
  slots after M ends. Physical release is the end of the last operation.
  Service ends at the **later** of result availability and physical release.
  The final return is already included in physical release.

## Replayed costs

All 48 programs passed. The 12 selected rows reduce to six extraction
rows because both bases agree before terminal readout. Each used 378
resets, 3,780 circuit CX, 504 measurements and 504 or 378 explicit H
for X or Z respectively. Expanded CX includes SWAP decomposition.

| Code | Assignment | Seed | Cycles | Gaps | Extraction | Expanded CX | SWAP | MOVE |
| --- | --- | ---: | --- | --- | ---: | ---: | ---: | ---: |
| Target | grid16 | 43 | 67410, 70200, 74118 | 2, 2 | 211732 | 104919 | 33713 | 0 |
| Target | aod1 | 43 | 81542 × 3 | 12, 12 | 244650 | 3780 | 0 | 16128 |
| Target | aod10 | 43 | 691832 × 3 | 102, 102 | 2075700 | 3780 | 0 | 16128 |
| A2 | grid16 | 37 | 68112, 73932, 72384 | 2, 2 | 214432 | 106269 | 34163 | 0 |
| A2 | aod1 | 43 | 81514 × 3 | 12, 12 | 244566 | 3780 | 0 | 16128 |
| A2 | aod10 | 43 | 691552 × 3 | 102, 102 | 2074860 | 3780 | 0 | 16128 |

Each pair below gives X then Z. The zoned programs each have 32,256
handoffs. Selected loaded distances including returns are 785,056 µm
for target and 784,504 µm for A2 in the scenario geometry.

| Code | Assignment | Readout | Results ready | Physical release | Service |
| --- | --- | --- | --- | --- | --- |
| Target | grid16 | 504 / 378 | 212238 / 212112 | 212236 / 212110 | 212238 / 212112 |
| Target | aod1 | 4156 / 4030 | 248792 / 248666 | 248806 / 248680 | 248806 / 248680 |
| Target | aod10 | 32470 / 32344 | 2108030 / 2107904 | 2108170 / 2108044 | 2108170 / 2108044 |
| A2 | grid16 | 504 / 378 | 214938 / 214812 | 214936 / 214810 | 214938 / 214812 |
| A2 | aod1 | 4156 / 4030 | 248708 / 248582 | 248722 / 248596 | 248722 / 248596 |
| A2 | aod10 | 32470 / 32344 | 2107190 / 2107064 | 2107330 / 2107204 | 2107330 / 2107204 |

The selected A2 placements differ. At matching seed 43 its grid
extraction takes 217858 slots. At matching seed 37 the zoned values are
244842 and 2077620. The grid uses more two-qubit gates. In both flight
scenarios the added transport occupies more slots than the grid exchanges
and waits. This observation is confined to these routes.

## Verification and limits

The [comparison reader](../../../scripts/platform_compare.py) binds the
complete fixed inventory by an external SHA-256. It reruns each original
profile reader on the submitted bytes, checks the saved inspection exactly
and checks the degree controls. Feasibility, source admission and the
signed Pauli checks remain obligations of those readers. A separate
[ledger](../../../scripts/platform_checks/replay.py) follows site owners,
checks the route family, charges raw events and reconciles both the plan
and the inspection. A route digest omits times and retains operations,
tracks and cells to check that flight repricing preserves the route.

First the same Steane task must pass in X and Z for one and three rounds
on all three assignments, seed 31. The [forward check](../../../scripts/platform_checks/ideal.py)
starts from the positive CSS orbit, with ancillas initially set to one
before reset. It follows integer amplitudes with a common Hadamard
normalization, keeping distinct measurement histories separate. It expands
SWAP and the zoned CX, moves into vacancies, retains measured atoms and
resets reused ancillas explicitly. It rebuilds the first, successive and
closing detector supports and the logical support in actual cell order.
All 12 traces give zero ancillary bits, zero detector and logical flips
and eight equiprobable terminal words (0, 30, 45, 51, 75, 85, 102, 120,
data wire zero least significant). The larger codes use the original
signed checks without an amplitude simulation.

The comparison record uses `qeclang.memory.d1.v1`, canonical sorted compact
ASCII JSON with no trailing newline. It contains `schema`, `body` and
`sha256` over the first two fields. The body binds file hashes, gate and
GB panels, per-candidate inputs and costs, selection and scope. Inspection
reconstructs the exact expected bytes. Comparison limits are 1,000,000
bytes, 150,000 items, depth 16, strings of 256 characters and 64-bit
integers. Profiles and saved verdicts are capped at 100,000 bytes each,
sources at 16,000,000 and programs at 8,000,000. The original format
limits still apply.

The compiler allowance is 60 seconds per candidate, one thread,
cooperative with no hard memory sandbox. The reported clock excludes
input admission, serialization and inspection. The grid used 38753–40248
events of 130000. The array used 21168–21294 of 30000. Neither cap cut a
route short. Applying 30000 uniformly would exclude every GB grid trace.
These are costs of complete plans under their own limits. They cannot
establish equal search effort, compilation speed or optimality.

A reported timeout or budget stop has null costs and unknown feasibility.
A missing small control blocks comparison. A reported GB stop leaves
the result `incomplete` with all outcomes retained and no selection.
Malformed, mismatched and out-of-family inputs are rejected. Check exit
status and discard partial output on failure. A fresh commitment cannot
authenticate a past run, producer identity or clock.

D2 would require dated device calibrations and a justified model of gate
errors, waiting, loss and notification, heating, cooling and readout.
None is available here. The two flight rates are D1 sensitivity settings.
Parallel P is unimplemented, leaving eight circuit pilot cells (two codes,
two bases, two probabilities) and its negative control absent. These
records support no hardware ranking, fault tolerance or error-rate claim.

## Reproduce the comparison

Run from the checkout with Stim 1.16.0 and NumPy for source export.
Use Bash, GNU sha256sum and a fresh directory. Both inspection passes
use the standard library and the checkout. Run all blocks in one shell.

```sh
set -eu
export LC_ALL=C OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
out=${out:-results/platform}
mkdir -p "$out"
d="$out/inputs"
mkdir "$d"
grid() { python -I -B -S scripts/static_memory.py "$@"; }
zone() { python -I -B -S scripts/mobile_memory.py "$@"; }
source_packet() {
    python -I -B scripts/memory_evidence.py export "$@" > "$d/$1-$2-$3.log"
}
candidate() {
    file="$d/$1-$2-$3-$4-$5"
    profile="$d/$1.log"
    src="$d/$2-$3-$4.log"
    if [ "$1-$4" = grid16-3 ]
    then
        grid candidate "$2" "$3" "$5" "$profile" --e4 "$src" > "$file.log"
        grid inspect "$2" "$3" "$5" "$profile" "$file.log" --e4 "$src" > "$file-check.log"
    else
        zone candidate "$@" "$profile" "$src" > "$file.log"
        zone inspect "$@" "$profile" "$src" "$file.log" > "$file-check.log"
    fi
}
grid profile grid16 > "$d/grid16.log"
for p in aod1 aod10
do
    zone profile "$p" > "$d/$p.log"
done
for t in 1 3
do
    for b in x z
    do
        source_packet steane "$b" "$t"
        for p in grid16 aod1 aod10
        do
            candidate "$p" steane "$b" "$t" 31
        done
    done
done
```

The small archive alone has 31 files. For this subset add `--small`
to both comparison commands below and skip the next block. Its only
successful status is `small_only`.

```sh
for code in target a2
do
    for b in x z
    do
        source_packet "$code" "$b" 3
        grid star "$code" "$b" "$d/grid16.log" --e4 "$d/$code-$b-3.log" > "$d/star-$code-$b.log"
    done
done
for p in grid16 aod1 aod10
do
    for seed in 31 37 41 43
    do
        case "$seed" in 31|41) codes="target a2" ;; *) codes="a2 target" ;; esac
        for code in $codes
        do
            for b in x z
            do
                candidate "$p" "$code" "$b" 3 "$seed"
            done
        done
    done
done
```

Save the inventory digest separately. For 135 files the inventory uses
one lowercase SHA-256, two spaces, the relative filename and LF per line,
ordered by filename bytes. A fresh run has different reported times and
therefore different hashes. For archival verification use the **original**
digest with the original inputs and record.

```sh
(cd "$d" && sha256sum *.log) > "$out/inventory"
pin=$(sha256sum "$out/inventory" | cut -c1-64)
compare() { python -I -B -S scripts/platform_compare.py "$@"; }
compare build "$d" --digest "$pin" > "$out/comparison.json"
compare inspect "$d" "$out/comparison.json" --digest "$pin"
```
