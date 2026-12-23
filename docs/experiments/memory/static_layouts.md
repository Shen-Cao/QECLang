# Check a sequential memory layout on a static grid

[Documentation](../../README.md) / [Experiments](../README.md) / [Memory](README.md)

Can the original check rows be measured in order using only neighbouring
sites? On a synthetic 16×16 grid a fixed ancilla has at most four
neighbours. Each check of the two [order-63 codes](../order_63/ordered_evidence.md)
needs ten. Direct stars are therefore infeasible. Allowing state exchanges
changes the answer. The examples below use 252 occupied sites and leave
the last four vacant throughout.

The task starts at the ideal known-state boundary of the
[sequential circuit](sequential_evidence.md). It ends with destructive
readout of the selected basis. Preparation, a layout restoration circuit
and classical decoding are outside the task. Costs are dimensionless
structural proxies. The abstract circuit's noise, fault responses and
failure rates do not transfer to the additional gates or waits.

## Reproduce the checks

Run from the checkout. The [driver](../../../scripts/static_memory.py)
and its reader use the standard library and repository code. Only generating
fresh sequential source packets requires Stim 1.16.0 and NumPy. Keep
the caller's profile and source separate from any submitted program.

First check the three-site line. Its two data wires and one ancilla
start and end at sites `[0,2,1]` in that order. Only site 1 accepts single
gates. Only 0→1 and 2→1 are legal CX directions. R on 1 takes [0,1),
the two CX take [1,3) and [3,5), and M on 1 takes [5,8). Cell 0 gives
the positive Z parity of sites 0 and 2 at time 10. This single check
has 3×8 − (1+4+4+3) = 12 idle site-slots.

```sh
set -e
out=${out:-results/static}
mkdir -p "$out"
layout() { python -I -B -S scripts/static_memory.py "$@"; }
layout profile line3 > "$out/line.json"
layout candidate zz z 0 "$out/line.json" > "$out/zz.json"
layout inspect zz z 0 "$out/line.json" "$out/zz.json"
```

Continue in the same shell. Check the small examples before the larger
ones. The degree test is independent of the seed. A result of `unknown`
means the degree bound alone did not settle feasibility. Each inspection
below must report `checked` to enter the cost table.

```sh
layout profile grid16 > "$out/grid.json"
source_packet() {
    src="$out/$1-$2.source"
    python -I -B scripts/memory_evidence.py export "$1" "$2" 3 > "$src"
    layout star "$1" "$2" "$out/grid.json" --e4 "$src" > "$src.star"
}
check_layout() {
    src="$out/$1-$2.source"
    plan="$out/$1-$2-$3.program"
    layout candidate "$1" "$2" "$3" "$out/grid.json" --e4 "$src" > "$plan"
    layout inspect "$1" "$2" "$3" "$out/grid.json" "$plan" --e4 "$src" > "$plan.check"
    python -I -B -S -c 'import json,sys
r=json.load(open(sys.argv[1]))
if r["status"] != "checked": sys.exit(1)
print(sys.argv[1],r["costs"])' "$plan.check"
}
for code in steane toric2 target a2
do
    for b in x z
    do
        source_packet "$code" "$b"
        case "$code" in steane|toric2) check_layout "$code" "$b" 31 ;; esac
    done
done
for seed in 31 37 41 43
do
    case "$seed" in 31|41) codes="target a2" ;; *) codes="a2 target" ;; esac
    for code in $codes
    do
        for b in x z
        do
            check_layout "$code" "$b" "$seed"
        done
    done
done
```

## Exchange contract

The [contract](../../../scripts/static_checks/contract.py) fixes two
`qeclang.static.profile.v1` assignments, `line3` and `grid16`. Export one
with `profile` for a complete machine-readable example. Every entry under
`resources` has a value, unit, synthetic source, Boolean `required` and
coverage of `modeled`, `omitted` or `unsupported`. All hard requirements
must be modeled. The reader checks every field against the chosen assignment.
Changing even one directed arc requires a separately specified profile.
These fixtures omit calibration, idle noise, leakage, loss and crosstalk.
Motion is fixed to none. Transport is unsupported.

Grid site 16r+c has coordinates (r,c), one qubit, either role, no bad sites
and both CX directions on each nearest-neighbour edge. R, H, CX and M take
1, 1, 2 and 3 slots respectively. A global exclusive group covers drive and
readout. Even disjoint operations run serially. Every occupied site stays
reserved through terminal readout. An exchange `SWAP(a,b)` means CX(a,b),
CX(b,a), CX(a,b), occupying both sites for six slots.

An external producer can replace the `candidate` command. Use the same
caller inputs and emit a canonical `qeclang.static.program.v1` object.
The closed envelope has `schema`, `body` and `sha256`, the latter over
the object containing only schema and body. All digests are lowercase
SHA-256 on compact sorted-key ASCII JSON with escaped non-ASCII, preserved
array order and no trailing newline. Duplicate keys and nonfinite numbers
are invalid. Booleans cannot stand in for counts.

* `body.request` binds code, basis, rounds, schedule S, seed, event and
  compiler ceilings, profile ID and byte digest, and the sequential file
  digest plus its checked source and frame digests. The line uses a fixed
  parity specification without a frame or sequential file.
* `body.producer` gives name and version. `seconds`, `event_limit`,
  `compiler_seconds`, `status` and `plan` complete the body. Compilation
  runs for at most 60 seconds with up to 130,000 events including macros.
  The [example producer](../../../scripts/static_checks/candidate.py)
  uses a monotonic clock from checked inputs through plan and cost
  construction. Admission, serialization, delivery and inspection are
  separate. The limits are cooperative, without process memory isolation.
* For status `candidate`, the plan contains `initial_map` and `final_map`
  indexed by circuit wire, then `rounds` (one event list per round),
  `readout`, `detectors`, `observables` and `costs`. For N wires, wire q
  starts at (q+seed) mod N on the grid. Data precede all X then all Z
  ancillas. The final map tracks wire labels even after destructive readout.
* Events use absolute nonnegative integer slots. R and H take
  `[start,gate,site]`, CX and SWAP take `[start,gate,a,b]` with the CX
  control first. Exchanges between occupied sites are allowed inside
  extraction rounds between source gates. The example walks the control
  horizontally then vertically until adjacent, reversing axis order to
  avoid holes in the last row. It keeps the new permutation. Other legal
  walks can be imported.
* `[start,"M",site,cell,ready]` writes one fresh cell, available two
  slots after M ends. All cells form a permutation of the sequential
  measurement indices. The example writes them in reverse order.
  Detector and logical supports must use the actual cell addresses in
  source order. All results are consumed offline. Between rounds the
  next reset waits for the preceding last result. After the third round
  terminal data readout starts immediately, using H then M for X, M for Z.
  No other gaps, feedback or parallel schedule are supported.

## What the reader establishes

The [reader](../../../scripts/static_checks/reader.py) first reruns the
sequential checks on immutable source bytes. These include original
ordered rows and frame, known state, measurement boundaries and the source
event map. It projects out channels and follows each physical operation
against the resulting circuit. Each accepted SWAP preserves the logical
state under the updated placement. Each remaining gate must act on the
specified wires in order. Thus the same ideal operations reach the same
record positions, up to the checked classical permutation.

A separate reverse pass expands the three CX of every SWAP and propagates
signed Pauli parities through the physical events. At a reset a remaining
X component fails the check. The pullbacks must give exactly the initial
ordered check generators, the closing same-basis checks and all selected
logical representatives on their starting sites. Individual terminal bits
can be random. The numbers of parity checks are 22 for Steane, 30 for
toric2, 471 for target and 469 for A2.

The inspection schema is `qeclang.static.inspection.v1`. Only `checked`
carries replayed costs, final mapping and record permutation. The
`evidence_ref` digest covers the full program. Producer identity and time
stay in `reported`. Save commitments separately for archival identity.
Matching digests do not authenticate who ran the compiler.

The profile and program limits respectively are 100,000 and 8,000,000
bytes, 10,000 and 1,000,000 JSON items, depths 10 and 14, integer widths
32 and 64 bits and strings up to 256 characters. The source has its own
[limits](sequential_evidence.md#record-scope-and-trust). Check both the
process exit code and the returned status. Discard partial stdout on error.

* Invalid input, unsupported capabilities and illegal candidates fail with
  a short diagnostic (`malformed`, `unsupported`, `invalid_candidate`).
  A count without a complete trace cannot establish feasibility.
* Reader limits reject with `budget_exhausted`. A compiler can instead
  submit `timeout` or `budget_exhausted` with a null plan. Such reports
  have no verified costs or feasibility conclusion.
* Only `star` can issue `infeasible`, limited to fixed direct adjacency
  without exchanges or relays. An illegal route proves nothing about
  other routes.

## Cost examples

Each cycle runs from first reset to last ancilla measurement end.
`extraction_slots_total` sums the three cycles and both two-slot waits.
`idle_site_slots` subtracts active gate site-slots from N times this
total. Initial placement is given (`setup_slots=0`), motion counts are zero.
Terminal readout adds 4 slots per data wire for X or 3 for Z, followed by
two slots until `output_ready`. Peak sites count reserved wires. Expanded
CX already includes three per SWAP.

| Code | Seed | Peak sites | SWAP | Expanded CX | Cycle slots | Extraction slots | Idle site-slots |
| --- | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| Steane | 31 | 13 | 223 | 741 | 534, 528, 510 | 1,576 | 17,434 |
| Toric2 | 31 | 16 | 458 | 1,470 | 1196, 872, 992 | 3,064 | 43,024 |
| Target | 43 | 252 | 33,713 | 104,919 | 67410, 70200, 74118 | 211,732 | 52,934,898 |
| A2 | 37 | 252 | 34,163 | 106,269 | 68112, 73932, 72384 | 214,432 | 53,609,898 |

For each GB and basis, choose the least extraction time among the four
seeds, breaking ties by expanded CX and then seed order. Extraction agrees
across bases for each seed. No final permutation is undone and cycles
vary, so multiplying the first cycle by three would give different costs.
These finite examples establish neither optimality nor hardware performance.
A different transport model requires its own profile, physical replay
rules and fresh fault analysis.
