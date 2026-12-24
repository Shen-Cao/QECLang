# Can one logical T meet a deadline?

[Documentation](../../README.md) / [Experiments](../README.md) / [Logical interfaces](README.md)

A [joint parity measurement](measurement.md) leaves one logical qubit in
two Steane blocks. For input `++`, suppose a single nominal factory can
try twice to supply a perfect magic state. Can the corrected T output
be ready by **absolute slot 168** with probability at least **7/8**?

Under the baseline assumptions the answer is **57/64**, just 1/64 above
the target. The denominator includes every original request. Changing
the deadline comparison from inclusive to strict would reverse that
answer. The probabilities here follow from a finite model. They carry
no information about the yield or speed of a particular machine.

## Reproduce the check

Run from the checkout with Python 3.11 or later. The trusted pin below
covers the complete [candidate](../../../examples/logical/steane_t_supply.json).
Keep it separate from an untrusted copy.

```sh
set -eu
out=${out:-results/logical-t}
mkdir -p "$out"
supply() { python -I -B -S scripts/magic_supply.py "$@"; }
pin=a5b523dfede73182b9885f4a08df5290c8f524ab58826242b1e3fa53880a47c4
supply export > "$out/candidate.json"
supply check "$out/candidate.json" --digest "$pin" > "$out/inspection.json"
supply inspect "$out/candidate.json" "$out/inspection.json" --digest "$pin"
```

The [driver](../../../scripts/magic_supply.py) exports 46,750 frozen bytes.
The [reader](../../../scripts/magic_checks/reader.py) builds a 65,139-byte
inspection. Its SHA-256 is
`e429184bad8b1aec36ac911330cef98eb2d010c7cfdb67070baa4750e78536d5`.
The last command recomputes that inspection, compares every byte and
returns `checked` with the two digests. The three commands need only the
repository and the standard library.

## Hand-off from the joint measurement

The reader pins and rechecks the complete [parent](../../../examples/logical/steane_zz.json),
its newly computed inspection, the original [ports](ports.md), ordered
frame, SSIP relation and ordered phase gates. The parent's nine nulls
and historical command strings retain their original meaning. Commands
are inert text and never supply paths to open or instructions to run.
SSIP supplies a code relation. The data here stay on wires 0 through 13.

| Prefix | Original operations | Absolute end |
| --- | --- | ---: |
| Encode A and B | 30 gates per block, 57 slots each | 114 |
| Phase on A | 7 gates | 121 |
| Copy parity | 6 CX | 133 |
| Measure wire 14 | 1 MZ | 136 |
| Wait for s | 2 slots | 138 |
| s = 0 | no correction | 138 |
| s = 1 | X on 7, 12 and 13 | 141 |

Both paths have closed the frame at their respective ready times r.
The prefix records gates and an abstract clock only. Incremental areas
begin at r. Absolute end times include the prefix. Wire 14 stays discarded.

## The ideal consumption circuit

T acts along Z′ on the positive P = Z_A Z_B sector. The twelve positive
checks and P have rank 13. The axes are X′ = Y_A X_B, Y′ = −X_A X_B
and Z′ = Z_A. In particular Y_A is **negative** physical YYY on 0,5,6.
Take |0′⟩ = |00⟩ and |1′⟩ = i|11⟩ in the original logical coordinates.
For ω = (1+i)/√2 and h = 1/√2 the target is diag(1,ω).
The supply assumption gives an independent resource on wire 15 with
amplitudes (h, hω). The resource is unencoded.

| Relative to issue c | Ordered events |
| --- | --- |
| [0,6) | CX from 0, 5 and 6 to 15, two slots each |
| [6,9) | Measure Z on 15 into m, then discard the wire |
| [9,11) | Wait for m, including the identity branch |
| m = 0 | Ready at c + 11 |
| m = 1 | S on 0,2,4,6 then S† on 1,3,5, ready at c + 18 |

The [signed replay](../../../scripts/magic_checks/injection.py) checks that
the CX sequence preserves the checks, sends X′ to X′X₁₅ and pulls Z₁₅
back to Z′Z₁₅. It checks that the seven phase gates preserve the signed
group and implement X′ → Y′, Y′ → −X′ and Z′ → Z′. This second phase
operation is conditional on m and costs seven slots when applied.

The conditional operators are K₀ = h diag(1,ω) and K₁ = h diag(ω,1).
Both have K†K = I/2. Applying S′ after outcome 1 gives ωhT, so the
corrected branches agree up to global phase. Each projection leaves
the resource in the fixed state |m⟩. The reader compares density matrix
updates with projections of four amplitudes and verifies purity.

For a surviving pole (x,y,z), the corrected vector is
(h(x−y), h(x+y), z). For `++`, outcome 1 changes (h,−h,0) to (h,h,0).
The 11 inputs give 22 parent rows. Four have zero probability and keep
null state, ready time and outcomes. Each of the 18 reachable rows has
two outcomes of conditional probability 1/2. The 36 leaves condition
on valid supply. The factory process below applies only to `++`.

## Supply and accounting

The [ledger](../../../scripts/magic_checks/ledger.py) follows one request,
`steane-zz-t-once-01`. The synthetic model `nominal-herald-v1` assumes
one machine occupying four nominal factory positions, an initially
empty one-state buffer and independent attempts with success probability p.
Each attempt holds the factory for d preparation slots plus two slots
until notification. Only a first failure permits a retry. A failed
attempt destroys its input without touching the data. A second failure
ends the request immediately, with unchanged corrected data and no T.

A success enqueues one state. Issue is instantaneous at c = max(g, t),
where g is the absolute opening time and t the successful notification.
Equal times still give peak stock one and zero buffer area. The state
occupies its working wire for nine slots after issue. No state is recycled.
Successful late paths run to completion and pay the full cost.

For baseline B, s is equiprobable. Each row below groups the two m
outcomes for a success. FF has no m or feedback gates.

| s | Supply | Notification slots | Issue | End for m = 0 / 1 or abort |
| --- | --- | --- | --- | --- |
| 0 | S | 144 | 148 | 159 / 166 |
| 0 | FS | 144,150 | 150 | 161 / **168** |
| 0 | FF | 144,150 | — | 150 |
| 1 | S | 147 | 148 | 159 / 166 |
| 1 | FS | 147,153 | 153 | 164 / **171** |
| 1 | FF | 147,153 | — | 153 |

In each s group the unconditional weights for S0, S1, FS0, FS1, FF
are (12,12,3,3,2)/64. Given s = 0 the on-time rate is 15/16. Given
s = 1 it is only 27/32. Conditioning on delivery instead of taking all
requests would give 19/20 and hide exhausted requests.

## Sensitivity at fixed demand

Each alternative changes one assumption. Only B decides the primary
question. Quantiles are the earliest absolute slots attaining 50%, 95%
and 99% of **delivered** mass including late completions.

| Case | p | d | g | On time | Late | Exhausted | Quantiles |
| --- | --- | --- | --- | --- | --- | --- | --- |
| B | 3/4 | 4 | 148 | 57/64 | 3/64 | 1/16 | 164,168,171 |
| Y | 1/2 | 4 | 148 | 11/16 | 1/16 | 1/4 | 164,171,171 |
| C | 3/4 | 6 | 148 | 27/32 | 3/32 | 1/16 | 166,172,175 |
| G | 3/4 | 4 | 152 | 15/32 | 15/32 | 1/16 | 164,170,171 |

The next table gives unconditional means per request. L runs from r
to completion or abort. W includes factory time and any buffer residence.
The smaller mean L for Y reflects more early failures.

| Case | Attempts | W slots | L slots | Factory position-slots | Buffered state-slots | Data wire-slots |
| --- | --- | --- | --- | --- | --- | --- |
| B | 5/4 | 75/8 | 735/32 | 30 | 15/8 | 5145/16 |
| Y | 3/2 | 41/4 | 169/8 | 36 | 5/4 | 1183/4 |
| C | 5/4 | 43/4 | 779/32 | 40 | 3/4 | 5453/16 |
| G | 5/4 | 201/16 | 837/32 | 30 | 81/16 | 5859/16 |

The factory pays four position-slots per occupied slot. The data pay 14L
wire-slots, including 14W waiting and either 6 or 13 busy wire-slots
on delivery. FF has zero busy slots. The resource pays nine wire-slots
per delivery. Keep these units separate. Physical factory size, real yield,
input and output quality, circuits, routing, storage decay, noise, control,
cycle duration, calibration, error budget and sustained throughput remain
unknown. This resource breakdown uses no external estimator. It makes no
claim about distillation, fault tolerance, decoding or machine performance.

## Evidence boundary

`qeclang.magic_supply.v1` and `qeclang.magic_supply.inspection.v1` use
closed schema/body/sha256 envelopes. The inner digest covers schema and
body in sorted compact ASCII JSON without a trailing newline. The outer
pin covers the entire file. The candidate binds request, parent, pins,
instrument, model, cases and claims. The inspection additionally records
the signed action, assumptions and event traces. Its gate digest covers
the canonical gates object alone. The parent after-state keeps four
integers. A reduced [n,d] is a rational and [a,b,d] means (a+b√2)/d,
with d positive. Complex entries are real/imaginary pairs in row-major
matrices. The reader uses exact arithmetic throughout.

Before replaying the parent, the reader checks the closed fields, types,
array lengths, allowed nulls and reduced fractions on the same bounded
input snapshot. This includes the supplied inspection for `inspect`.
A non-string schema is malformed. An unknown string version is unsupported.
Well-formed claims still require independent replay. For example, changing
the baseline rate to 55/64 passes structural checks and fails when the
ledger is recomputed.

Events have [id,kind,start,end,targets,predecessors] with local sequential
IDs from zero and only the immediate predecessor. Targets are strings
for factory, buffer, data, m, qN or token:j (local attempt j).
Data readiness and port opening are external clock constraints.
A successful herald ends before or at issue. Enqueue precedes issue
which precedes CX. Discard precedes feedback wait. Only its end enables
the m branch. Inspection replays every prefix and compares exact bytes.

Candidate and inspection bounds are 250,000 and 500,000 bytes, 30,000
and 60,000 items including keys, depth 24, string length 512 and
64-bit integer magnitudes. The fixed work reservation is 1,108,288,
including the parent. Both checking commands accept a single
`--max-work` from 0 to 2,000,000, defaulting to the maximum.

Evidence commands exit 1 on rejection. Before delivery stdout stays
empty. Always check the exit code and discard partial writes on failure.
Writable stderr receives a short JSON diagnostic. Malformed input,
unsupported versions, invalid claims, budget exhaustion, timeout, input
and output I/O failures and unexpected execution errors are distinct.
An interrupted write raising `TimeoutError` reports `timeout`, even if a
prefix escaped. Ordinary delivery failures report `output_io`.
An external timeout invalidates the run. Neither rejection nor timeout is an
FF outcome. Without verified parent signs, branch probabilities, meter
separation and conserved inventory, the reader issues no inspection.
