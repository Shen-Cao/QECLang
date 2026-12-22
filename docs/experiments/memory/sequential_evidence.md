# Replay sequential CSS memory evidence

[Documentation](../../README.md) / [Experiments](../README.md) / [Memory](README.md)

The E4 experiment checks a known stabilizer state, the ordered extraction
circuit and the resulting detector error model (DEM). The examples cover
Steane, the 2×2 toric code and the two [ordered order-63 codes](../order_63/ordered_evidence.md).
X and Z are separate readout experiments. The results give no fault distance,
decoder performance, threshold or arbitrary-input encoding guarantee.

## Run from the checkout

Export requires the [circuits extra](circuits.md#optional-stim-boundary)
with Stim 1.16.0 and NumPy. The reader runs with site packages disabled. Run the
small cases first. Stop if inspection fails, including any missing logical
output or mismatched single-fault response.

```sh
set -e
out=${out:-results/sequential}
mkdir -p "$out"
for code in steane toric2 target a2
do
    rounds="1 3"
    case "$code" in target|a2) rounds="1 3 5" ;; esac
    for t in $rounds
    do
        for b in x z
        do
            file="$out/$code-$b-$t.json"
            python scripts/memory_evidence.py export "$code" "$b" "$t" > "$file"
            python -I -B -S scripts/memory_evidence.py inspect "$code" "$b" "$t" "$file"
        done
    done
done
```

For the zero-rate control, run the following in the same shell.

```sh
python scripts/memory_evidence.py export steane z 1 --no-storage > "$out/control.json"
python -I -B -S scripts/memory_evidence.py inspect steane z 1 "$out/control.json" --no-storage
```

The [driver](../../../scripts/memory_evidence.py) writes canonical record
bytes without a trailing newline. Inspection requires the caller's case,
basis, round count and noise choice. Invalid evidence exits nonzero.
A checked record with `dem_admission=budget_exhausted` describes the circuit
and the expected refusal. Its `graph` is null.

**Check the exit status before using stdout.** Both commands leave stdout
empty on rejection before output starts. They write bytes directly and
continue after a short write. If delivery fails, including when a nonblocking
pipe would block, the command exits 1 with `output_io`. Discard any bytes
already written. An inspection that lost only its final newline can still
parse as a `checked` verdict.
The delivery rules cover evidence, verdicts and rejection diagnostics.
The command parser handles `--help` separately.

With writable stderr, a failure produces one JSON diagnostic of at most
128 bytes including the newline. It contains `status=rejected`, a
machine-readable `category` and a fixed `reason`. Diagnostics omit arguments,
file paths and exception text. Invalid command syntax exits 2. Execution
failures exit 1. Input categories distinguish missing, inaccessible,
unreadable, oversized and invalid data.

Before converting the requested circuit, export checks Stim and NumPy,
including for five rounds. It runs a separate noiseless `M 0` reference
measurement and checks the returned Boolean array, bit indices and
little-endian packing. This triggers NumPy compatibility modules that Stim
can load on its first array return. The probe contributes no measurements
or events to the evidence.

A missing top-level package gives `dependency_missing`. Unreadable or
damaged dependencies encountered during import or the array probe give
`dependency_load_failed`. A different Stim version gives `version_mismatch`.
Failures converting the requested circuit after admission retain the
`conversion_failed` category. A dependency failure cannot serve as evidence
of a DEM budget refusal.

## Inputs, boundaries and resource counts

For each GB the producer embeds the witness-only E2 record. The reader
checks its pinned construction, ordered expansion and complete frame.
A2 already uses row offsets. Keep both 63-row lists, including dependent
rows, and the physical VV then CC column order. Both ordered logical lists
must match the representatives selected by the existing memory builder.

Positive independent checks and all positive logical generators of the
selected basis fix the initial data state. Reduced checks are used only
for that state specification. Ancilla n+j measures original check j.
X rows precede Z rows. CX runs from ancilla to data for X and from data
to ancilla for Z. Each row visits sites in increasing order. TICK ends
a round without specifying gate durations.

For m retained rows the ancilla record is i = rm+j, with r starting at
zero. Detector i uses record i alone in round zero and records i−m and i
thereafter. Final data site q has record Tm+q. The last detectors combine
each same-basis check's final ancilla result with its data parity in row
order. Observables follow the same-basis frame order on those final data.
The reference stores raw measurements, their parities, relative flips
and the output support from toggling each measurement individually.
In these examples the actual Stim reference was all zero. The reader
pins that raw convention as well as checking the equations. A random
ideal data readout can differ from the reference.

Each [fault channel](circuits.md#fault-placement) has probability 0.001.
Preparation is ideal. Idle, leakage, routing and flag operations are
omitted. The GB circuits use 126 data and 126 ancilla qubits. Every round
has 1,260 CX, 126 H, 126 resets and 126 ancilla measurements outside the
ideal preparation. Per round the branch budget is
15×1,260 + 3×126 + 3×126 + 126 + 126 = 19,908. Include another 126
readout flips. The DEM work proxy multiplies this total by the number
of detectors plus k, with k = 30 for target and 28 for A2.

| T | Measurements | Detectors | Branches | Target work | A2 work | Default DEM admission |
|---:|---:|---:|---:|---:|---:|---|
| 1 | 252 | 189 | 20,034 | 4,387,446 | 4,347,378 | Within budget |
| 3 | 504 | 441 | 59,850 | 28,189,350 | 28,069,650 | Within budget |
| 5 | 756 | 693 | 99,666 | 72,058,518 | 71,859,186 | Refused |

At T=5 the 50,000,000 limit rejects native DEM analysis before conversion.
The circuit and boundary records remain available. This result assumes
all five rates are positive. Removing round-start storage in the Steane Z
control omits seven locations and 21 branches, changing work from 4,180
to 3,970. Recount after changing any noise or gate table.

## Reading the event map

The [producer](../../../scripts/memory_checks/producer.py) retains the
native IR, Stim text and raw DEM. It uses the strict compiler with
`decompose_errors`, `flatten_loops`, `allow_gauge_detectors` and
`approximate_disjoint_errors` all false. For successful conversions,
one noiseless Stim flip-simulator lane per nonidentity Pauli branch gives
the full detector and observable response. Each `model.events` entry holds
a zero-based IR operation index and a list of matching DEM error indices.
Look up the operation for its targets and placement. Single flips have
one entry. Depolarizing branches use lexicographic I,X,Y,Z order on
the ordered gate targets, omitting the all-identity word. A silent branch
has index −1. Multiple branches can have the same response.

| Input | T | Physical locations | DEM mechanisms X / Z | Detector and logical targets X / Z |
|---|---:|---:|---:|---:|
| Target | 1 | 1,890 | 9,140 / 5,058 | 180,492 / 96,734 |
| Target | 3 | 5,418 | 28,544 / 24,462 | 583,484 / 484,146 |
| A2 | 1 | 1,890 | 9,124 / 5,090 | 169,224 / 92,398 |
| A2 | 3 | 5,418 | 28,528 / 24,494 | 548,996 / 460,918 |

There is one probability per mechanism. All four presentations retained
every logical output and had hyperedges. Physical branches at one
depolarizing location are mutually exclusive. Independent DEM mechanisms
can combine and reparameterize them.

The [offline event checker](../../../scripts/memory_checks/events.py)
propagates output parities backwards through Clifford gates and resets.
It compares every branch, reconstructs the ordered binary detector and
logical maps, and checks their joint fingerprint with the probabilities.
It rejects missing or extra responses, duplicate targets, missing
logical outputs and isolated detectors in this fixed suite.

For a uniform depolarizer of total rate p with m nonidentity branches,
any nonconstant binary parity on the local Pauli space is odd on
h = (m+1)/2 branches. Its expected sign is 1−2ph/m. Giving each branch
an independent sign bias of (1−2ph/m)^(1/h) reproduces every such parity.
Constant parities stay fixed. Biases multiply for equal response masks.
The reader checks the resulting probabilities to absolute tolerance
2×10⁻¹⁴. For one round it also enumerates the complete joint output
distribution on Steane (1,024 outcomes) and toric (16,384 outcomes) by
XOR convolution, requiring total variation below 10⁻¹². Larger outputs
use the branch and probability checks without dense enumeration.

## Record scope and trust

The `qeclang.memory.e4.v1` envelope contains `schema`, `body` and `sha256`.
The digest covers the object containing only schema and body in compact
sorted-key JSON with ASCII escapes. It binds content without authenticating
execution. The [reader](../../../scripts/memory_checks/reader.py) admits
up to 16,000,000 bytes, 600,000 JSON items, depth 24, 128-bit integers
and 10,000,000 characters per string. It accepts only the observed flat
error instructions, up to 1,000,000 targets, and the specific H/CX
preparation vocabulary. It checks the synthesized initial state by
conjugating generators back to the reset state, then verifies extraction,
absolute and relative record indices, event coverage and budget arithmetic.

Stim version, actual option use, the native refusal, reference acquisition
and 32 noiseless shots per packet remain producer reports. Offline
inspection checks their data and consistency. It cannot attest that a
particular process ran. No noisy decoding trials enter these records.

The offline command loads shared definitions and helpers from
`rate_optimum.e2_record`. It calls neither the E2 nor the E4 producer
and imports neither Stim nor `memory_checks.producer`. Direct Python callers
are assumed to supply ordinary strings for the case and basis, as the CLI does.
