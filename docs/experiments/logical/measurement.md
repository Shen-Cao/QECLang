# Check one joint logical Z measurement

[Documentation](../../README.md) / [Experiments](../README.md) / [Logical interfaces](README.md)

Measuring the parity of two Steane blocks leaves **one** logical qubit.
The outcome determines the sign of the new check. A conditional X on
block B returns that check to the positive sector while preserving all
three signed coordinates of the surviving qubit.

This example connects two different constructions through the measured
operator. SSIP supplies a 17-qubit **code relation**. The circuit checked
here uses 14 data qubits and one meter. Its gate sequence, branches and
correction are specified separately in the [example](../../../examples/logical/steane_zz.json).

## Run offline

From the checkout, use Python and a shell. The digest below pins the
entire example. Keep a trusted pin separate from the file it identifies.

```sh
set -eu
out=${out:-results/joint-z}
mkdir -p "$out"
joint() { python -I -B -S scripts/logical_measurement.py "$@"; }
pin=6dce95f847422aea3d792290520dc1c99e4eec4c4f749f4e03990d711f355127
joint export > "$out/candidate.json"
joint check "$out/candidate.json" --digest "$pin" > "$out/inspection.json"
joint inspect "$out/candidate.json" "$out/inspection.json" --digest "$pin"
```

The [driver](../../../scripts/logical_measurement.py) exports a frozen
data file. The [reader](../../../scripts/measurement_checks/reader.py)
recomputes the inspection from that input. The last command compares
exact bytes and returns `checked` and both digests. These commands run
with the standard library and repository alone. They import neither
the source extractors nor external quantum or numerical packages.

## What the merge establishes

The separate [capture script](../../../scripts/measurement_checks/extract_ssip.py)
uses SSIP 0.1.1. It calls
`external_merge_by_indices(Steane_code, Steane_code, [1,4,6], [1,4,6], basis="Z", depth=1, return_data=True)`.
The nested source contains the invocation, complete binary matrices,
added sites and checks, and logical supports in zero-based order.
The optional extractor uses a single write. Check all 1,719 bytes and the
digest even on exit zero, then compare with the verified candidate. Keep
raw diagnostics local as they may include paths. To repeat only the capture, use an existing isolated SSIP 0.1.1
environment after the offline commands. The SHA-256 of the normalized
source envelope is
`9b2d396776c06aea7c8c406406b95b8eca6b7a1cbf987f085cfb4bade02723be`.

```sh
set -eu
capture=$(mktemp -d "$out/capture.XXXXXXXX")
python -IB scripts/measurement_checks/extract_ssip.py > "$capture/ssip.json"
python -IBS - "$out/candidate.json" "$capture/ssip.json" <<'PY'
from pathlib import Path
import hashlib, json, sys
raw = Path(sys.argv[2]).read_bytes()
pin = "9b2d396776c06aea7c8c406406b95b8eca6b7a1cbf987f085cfb4bade02723be"
if len(raw) != 1719 or hashlib.sha256(raw).hexdigest() != pin:
    raise SystemExit("Incomplete or unexpected capture")
source = json.loads(Path(sys.argv[1]).read_bytes())["body"]["ssip"]
expected = json.dumps(source, sort_keys=True, separators=(",", ":")).encode("ascii")
if raw != expected:
    raise SystemExit("Capture differs from the checked candidate")
PY
```

The [merge check](../../../scripts/measurement_checks/merge.py) recomputes
CSS orthogonality and ranks 6 and 9 for PX and PZ on 17 sites. Thus the
merged code has k = 2. With the 17 by 14 map M, Z supports embed by M
and X supports restrict by its transpose. The old Z rows embed exactly
as PZ rows 3 through 8. All six X rows restrict to the ordered input
checks. The old and new logical pairs commute with the checks and have
identity X/Z pairing. Both input logical Z classes map to the old Z
class. The old X restricts to X_A X_B modulo checks. The new X restricts
to a check and the new Z lies outside the embedded inputs plus Z checks.

Sites 6,7,8 cancel in the product of new Z checks 0,1,2. Its support
0 through 5 pulls back to 1,4,6 and 8,11,13. In each block, 146 and the
[logical port](ports.md) representative 056 differ by 0145, the XOR of
positive Z rows 0246 and 1256. This identifies the joint logical Z
without changing wire order. Only this relation transfers to the
physical experiment. There is no execution of a 17-site surgery circuit.

## Physical circuit and output frame

Each stage lists its name, start, exclusive end, predecessor names and
serial gate list. The input ports are 0 and 7. All other sites start
in zero. The reader checks the complete embedded port candidate and
replays the signed Clifford maps. It also checks every physical stage
against those gate lists and frame supports.

| Slots | Operation |
| --- | --- |
| [0,57), [57,114) | Encode A on 0–6 and B on 7–13, 30 gates each |
| [114,121) | W = S on logical A, seven single-site gates |
| [121,133) | CX from 0,5,6,7,12,13 in order to meter 14 |
| [133,136) | Measure Z on 14 into bit s and discard only 14 |
| [136,138) | Wait two slots for the result |
| s = 0 | Identity, output ready at 138 |
| s = 1 | X on 7,12,13 in [138,141), output ready at 141 |

Pulling Z on the meter back through the CX gates gives positive
Z on the input meter times P = Z_A Z_B. The meter starts in the +1
sector. The outcome therefore satisfies P = (−1)^s. The twelve original
checks plus (−1)^s P have rank 13 on the 14 retained sites. This leaves
one logical pair. In the convention i^p X^x Z^z, positive logical
Y_A = i X_A Z_A has phase exponent 1 and physical label `-YIIIIYY`
on A. The transported axes are

* X′ = (W X_A W†) X_B = Y_A X_B
* Z′ = Z_A
* Y′ = i X′ Z′ = −X_A X_B.

X′ and Z′ anticommute. Both commute with P and the old checks.
The frame correction is I or X_B, applied once as physical gates.
X_B anticommutes with P and commutes with the remaining axes and all
old checks. The two projected branches are orthogonal before correction.
After correction their data may coincide. The classical record keeps s.

## Exact conditional truth table

The first character addresses A. Here i and j denote the +1 and −1
Y eigenstates. Each pole is the unit expectation vector along the
named signed axis in (X′, Y′, Z′) order. For example −Z means (0,0,−1).
Each cell gives probability and pole. The pole is unchanged by the
correction. P goes from +1 or −1 according to s to +1 on every realized
branch. A zero-probability branch has no conditional state.

| Input | s = 0 | s = 1 |
| --- | --- | --- |
| 00 | 1, +Z | 0, — |
| 01 | 0, — | 1, +Z |
| 10 | 0, — | 1, −Z |
| 11 | 1, −Z | 0, — |
| +0 | 1/2, +Z | 1/2, −Z |
| +1 | 1/2, −Z | 1/2, +Z |
| ++ | 1/2, +X | 1/2, +X |
| +− | 1/2, −X | 1/2, −X |
| −+ | 1/2, −X | 1/2, −X |
| i+ | 1/2, +Y | 1/2, +Y |
| j+ | 1/2, −Y | 1/2, −Y |

The reader propagates P, each remaining axis A and each PA back
through the raw gates. For t = (−1)^s the branch probability is
(1 + t⟨P⟩)/2. When positive, the conditional moment is
(⟨A⟩ + t⟨PA⟩)/(1 + t⟨P⟩). The unit pole supplies the fourteenth
independent signed generator of the conditional data state.

An [independent amplitude calculation](../../../scripts/measurement_checks/amplitudes.py)
uses pairs of integers and a common normalization. It recomputes each
input through the two encoders, phase, couplings and conditional gates.
For each s, removing the fixed meter bit must leave exactly the data
amplitudes selected by the parity projector, including their phases.
This verifies factorization into the measured meter and pure conditional
data. The reader checks all twelve stabilizers before and after correction,
both branch weights and every conditional moment. The two methods must
agree exactly. Total probability is one with no postselection.

## Evidence and limits

Only `export`, `check` and `inspect` provide checked output delivery.
`--help` produces no evidence. Enforce wall time separately from the
arithmetic budget. Discard partial output on error or external timeout
and treat the operation as unverified.

The schemas are `qeclang.logical_measurement.v1` and
`qeclang.logical_measurement.inspection.v1`. Each envelope adds `sha256`
to the object containing `schema` and `body`, hashing those two fields
as compact sorted ASCII JSON without a final newline. Candidate fields
are `ports`, `ssip`, `program` and `truth`. Both sources have separate
fixed pins. Source metadata records provenance claims only. The truth
table stores probabilities as reduced numerator-denominator pairs.
Each conditional array lists P, X′, Y′, Z′ in order, or `null` for
an impossible outcome. The inspection includes the merge identities,
signed images, timing, corrections and recomputed table.

Candidate and inspection limits are 250,000 and 500,000 bytes,
30,000 and 60,000 JSON items, depth 24, strings of 512 characters
and 64-bit integers. The fixed work reservation is
100,000 + 11 × (256 × 256 + 1,024) = 832,160 units. The first allowance
covers the bounded matrices and signed replay including the 139 logical
port gate visits. Each input reserves 256 passes over at most 256 words
(four initial terms and six Hadamards) plus scalar checks. This is a
structural budget, independent of elapsed time. Set `--max-work` on
check or inspect to lower the default 2,000,000. Smaller budgets than
the reservation fail before replay.

The [tests](../../../tests/test_logical_measurement.py) reseal bad
candidates including a row-equivalent change to the measured product,
an incorrect Y sign, a swapped outcome, a fabricated conditional state,
an operation on the discarded meter and feedback at slot 137. Any
failed check withholds the entire inspection. Malformed records,
unsupported schemas, invalid candidates, exhausted budgets, interruptions
and I/O failures give no evidence of infeasibility. Check the exit code.
Rejection before delivery leaves stdout empty. Discard any partial bytes
on output failure.

This fixed ideal measurement covers neither general surgery nor
end-to-end SSIP or TQEC integration. There is no magic supply, resource
extrapolation, noise, decoder, fault-tolerance or hardware timing claim.
