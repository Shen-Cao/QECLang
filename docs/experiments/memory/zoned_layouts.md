# Replay a zoned neutral-atom memory trace

[Documentation](../../README.md) / [Experiments](../README.md) / [Memory](README.md)

This experiment asks whether the ordered measurements of a known positive
CSS state can survive changes of physical location. It tracks each atom
through static traps, a mobile tweezer, a gate zone and a readout zone.
The [sequential source](sequential_evidence.md) fixes the code, frame,
basis, measurement order and logical readout. The [grid](static_layouts.md)
and zoned readers use the same signed Pauli check.

The only modeled evolution during transport is preservation of the
qubit state. All slot counts are scenario costs. The ideal input is
already placed, all atoms survive and the task ends after data readout
and return. There is no physical encoding, fault-tolerance or device
performance claim.

## Constraint sources and choices

Both sources were consulted on 2026-12-23.

| Key | Basis for the model | Use in this experiment |
| --- | --- | --- |
| B | [Bluvstein et al., Logical quantum processor based on reconfigurable atom arrays](https://eapg.mit.edu/wp-content/uploads/2024/12/Logical_Quantum_Processor_Bluvstein_Nature.pdf#page=9), Methods, “Programming circuits”, zone parameter choices and shuttling and transfers | Static SLM traps and mobile AOD traps with handoffs. Moving rows and columns retain order. Within a gate site the pair is at most 2 µm apart. Atoms at different gate sites are at least 10 µm apart during a gate. |
| L | [Lin, Tan and Cong, Reuse-Aware Compilation for Zoned Quantum Architectures Based on Neutral Atoms](https://arxiv.org/html/2411.11784v1), section III, figures 2–3 | Reference geometry with storage, entangling and readout zones, 3 µm storage pitch, paired SLM gate traps, 12 µm horizontal gate-site pitch and 10 µm zone separation. These are design parameters. |
| Scenario | [Closed assignments](../../../scripts/mobile_checks/contract.py) | Array sizes, coordinates, channels, clearances in flight, durations, ideal directed gate macro, atom-retaining readout, reset, timing barriers and the lossless assumption are choices for this study. |

SLM means spatial light modulator. AOD means acousto-optic deflector.
One active row and one active column give a single moving trap.
This restriction rules out simultaneous exchanges and crossing motions.
Multi-tone control, simultaneous pulses, live feedback, refill and
erasure handling are unsupported. In particular, B describes pushout
during imaging. Here the atom stays available for return and reset.
An imaging trap and an ideal retaining measurement are explicit assumptions.
Calibration, heating, recooling, loss and its notification time, leakage,
idle noise, trap control errors, empty-beam positioning time and crosstalk
are omitted. The original circuit noise and decoder results apply only
to the original circuit.

## Run from the checkout

Export needs Stim 1.16.0 and NumPy. The layout commands and offline
inspections need only the checkout and the Python standard library.
Run these blocks in one shell. Use a fresh output directory.

```sh
set -e
out=${out:-results/zoned}
mkdir -p "$out"
zoned() { python -I -B -S scripts/mobile_memory.py "$@"; }
grid() { python -I -B -S scripts/static_memory.py "$@"; }
grid profile grid16 > "$out/grid16"
for p in aod1 aod10
do
    zoned profile "$p" > "$out/$p"
done
source_file() {
    python -I -B scripts/memory_evidence.py export "$1" "$2" "$3" > "$out/$1-$2-$3.source"
}
trace() {
    src="$out/$2-$3-$4.source"
    file="$out/$1-$2-$3-$4-$5"
    if [ "$1-$4" = grid16-3 ]
    then
        grid candidate "$2" "$3" "$5" "$out/grid16" --e4 "$src" > "$file"
        grid inspect "$2" "$3" "$5" "$out/grid16" "$file" --e4 "$src" > "$file.check"
    else
        zoned candidate "$@" "$out/$1" "$src" > "$file"
        zoned inspect "$@" "$out/$1" "$src" "$file" > "$file.check"
    fi
    python -I -B -S -c 'import json,sys
r=json.load(open(sys.argv[1]))
if r["status"] != "checked": sys.exit(1)
print(sys.argv[1],r["ideal_parities"],r["costs"])' "$file.check"
}
for t in 1 3
do
    for b in x z
    do
        source_file steane "$b" "$t"
        for p in grid16 aod1 aod10
        do
            trace "$p" steane "$b" "$t" 31
        done
    done
done
```

For the [two ordered GB codes](../order_63/ordered_evidence.md), keep
each basis separate. Use the same source bytes for each profile. Run
the grid first. The fixed direct star fails the degree test, so its
grid control uses exchanges.

```sh
for code in target a2
do
    for b in x z
    do
        source_file "$code" "$b" 3
        grid star "$code" "$b" "$out/grid16" --e4 "$out/$code-$b-3.source"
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
                trace "$p" "$code" "$b" 3 "$seed"
            done
        done
    done
done
```

An external trace can replace the candidate file. To recheck it, supply
the platform name, code, basis, rounds, seed, profile file and source file
separately, then the program. For example, after the commands above run

```sh
zoned inspect aod1 target x 3 43 "$out/aod1" "$out/target-x-3.source" "$out/aod1-target-x-3-43"
```

## Physical and timing rules

The two `qeclang.zoned.profile.v1` assignments differ only in their ID
and flight ratio. Every resource has a value, unit, source, coverage and
Boolean requirement. Required resources must be modeled. The reader
checks the complete assignment, including source keys and omissions.
A different geometry or capability needs its own contract.

* Trap 16r+c has coordinates (3c,3r) µm in a 16×16 storage array. Each
  trap holds one two-level atom. For N data and ancilla wires in total,
  wire q starts at (q+seed) mod N. The two ordered pairs (256,257) and
  (258,259) lie at x = 21,23 and 33,35 µm respectively, y = 60 µm.
  Trap 260 at (21,−15) is for imaging. Storage ends 15 µm from each
  other zone along y.
* All operations are serial. R and H use storage, M uses imaging.
  A CX uses the left member of a gate pair as control and the right
  as target. Local H on the target before and after CZ is included in
  the two-slot macro. The reader checks pair distance, spectator isolation
  and absence of other atoms in the illuminated zone.
* A MOVE travels between the atom's home (x,y) and work trap (u,v).
  It takes the axis-aligned path through (a,y), (a,b), (u,b), reversed
  for return. The submitted track a is an integer from 0 to 46 µm,
  different from x and u. Lane b is 54 µm for gates and −9 µm for
  imaging. The carrier owns the endpoints and path for the entire
  half-open interval. Loading and unloading each cost one slot.
  Each leg costs 2ρ times its length rounded up in units of 12 µm,
  with ρ = 1 or 10. This is a per-leg sensitivity assumption. The
  reader checks at least 1 µm clearance along the entire path. With
  integral coordinates a closest point on each leg is integral.
* R/H/CX/M cost 1/1/2/3 slots. Each M writes a unique cell available
  two slots later. Only the next round or the final readout block
  waits for the preceding last result. The measured atom returns
  before the next block. Terminal X readout uses H then M. All atoms
  return home at every block boundary. No gaps or overlaps are admitted.
* The [example candidate](../../../scripts/mobile_checks/candidate.py)
  picks the pair minimizing total horizontal endpoint displacement,
  taking the first pair on a tie. It takes the track one unit right
  of the home column, or left if needed. It returns both operands
  after every CX, and writes outcomes in reverse cell order. Other
  valid tracks and classical permutations can be checked.

## Interchange and trust

Programs use `qeclang.zoned.program.v1`. The envelope has `schema`,
`body` and `sha256` over the first two fields. Use compact sorted-key
ASCII JSON, escaped non-ASCII, preserved array order, no final newline
and lowercase SHA-256. Duplicate keys, unknown fields, nonfinite
numbers and Boolean counts are rejected. Profile/program caps are
100,000/8,000,000 bytes, 10,000/1,000,000 JSON items, depth 10/16,
32/64-bit integers and 256 characters per string. The source retains
its [own limits](sequential_evidence.md#record-scope-and-trust).

The body binds `request`, `producer` (name and version), `seconds`,
`event_limit`, `compiler_seconds`, `status` and `plan`. The request pins
the profile and sequential file digests, checked source and frame,
code, basis, rounds, S schedule, seed and ceilings. A candidate plan
contains `initial_map`, `final_map`, per-round event arrays in `rounds`,
terminal `readout`, `detectors` and `observables` in physical cell
addresses, and `costs`. Maps are indexed by wire. Events begin with
`[start,end,gate,sites,locks]` in absolute slots. MOVE appends the track
and M appends cell then ready time. The lock list must exactly match
the gate's ordered resource declaration. A one-round Steane grid control
uses the same new envelope with the [static plan format](static_layouts.md#exchange-contract).
Three-round grid controls retain the original driver and schema.

The [offline reader](../../../scripts/mobile_checks/reader.py) verifies
the source, replays occupancy, timing and the physical gate operands,
and resolves every absolute measurement index back to its cell.
After checking a transfer into a vacancy it represents that change of
coordinates by an exchange with an empty wire for the grid reader's
signed Pauli pullback. This introduces no physical CX charge. Each
check result, closing data check and logical representative must pull
back to the requested initial sites. Steane has 10 such parities at
one round and 22 at three. The target and A2 have 471 and 469 at three.
The [tests](../../../tests/test_mobile_memory.py) also check 32 ideal
Steane shots per configuration with explicit H–CZ–H and actual write
addresses. Single terminal bits can be random.

Only a `checked` inspection supplies replayed costs. The zoned inspection
schema is `qeclang.zoned.inspection.v1`. Its `evidence_ref` binds the entire
program. Keep trusted digests separately. Producer identity, timing and
execution history remain reports. Compilation has a cooperative 60-second
limit after source admission and through cost construction, with 30,000
zoned events or 130,000 grid events. Serialization and inspection are
separate. There is no process memory sandbox.

Always check exit status and discard partial output on delivery failure.
Malformed data, unsupported profiles or operations, illegal candidates
and reader budget exhaustion give short diagnostics and nonzero exits.
Reported `timeout` and `budget_exhausted` can be delivered successfully
with a null plan and no costs. They leave feasibility unknown. A failed
route does not prove infeasibility. Only the separate static degree test
can establish that limited obstruction here.

## Structural examples

Each round spans first reset to last ancilla M end. Add the inter-round
return intervals once. Final return after the last ancilla M and terminal
data operations including their returns are in `readout_slots`.
`output_ready` is the last classical availability time and can precede
`program_slots`, the final release. `idle_site_slots` sums idle reserved
qubit slots during extraction. A flight occupies one atom despite locking
two endpoints. `peak_sites` counts atoms, with 261 installed traps.
Distance, transfers and transport time cover the entire program.

For each GB, basis and ratio, select among the four legal candidates
by extraction slots, then CX count, then seed order. Seed 43 was selected
in every such cell. X and Z gave the same extraction counts. Each trace
includes 3,780 CX, 16,128 loaded flights and 32,256 handoffs.

| Code | Flight ratio | Three extraction cycles in slots | Two returns | Extraction total |
| --- | ---: | --- | --- | ---: |
| Target | 1 | 81542 each | 12 each | 244650 |
| Target | 10 | 691832 each | 102 each | 2075700 |
| A2 | 1 | 81514 each | 12 each | 244566 |
| A2 | 10 | 691552 each | 102 each | 2074860 |

The ratios isolate one timing assumption on a fixed single-carrier
architecture. The examples establish no general routing optimum or ranking.
If only one platform has a valid trace, report its structural costs and
the other platform's failure classification alone. A comparative study
would need matched service boundaries, independent accounting and separate
support for any calibration or fault model.
