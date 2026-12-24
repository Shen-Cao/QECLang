# A joint X measurement on two four-site blocks

[Documentation](../../README.md) / [Experiments](../README.md) / [Logical interfaces](README.md)

Measuring one joint X on two `[[4,2,2]]` blocks leaves **three logical
qubits**. On input `++00` the first two outputs each have zero mean X, Y
and Z. Their joint XZ and ZX means are both −1. Checking just the separate
qubits would miss a sign error in these correlations.

This experiment starts from four bare logical inputs. It uses the local
`css_4_2_2` [reference](../../../src/qeclang/catalog/references.py)
and a hand-specified encoder. It shares signed Clifford operations and
integer amplitude arithmetic with the [Steane example](measurement.md).
It has its own physical inputs, meter direction and output frame.

## Reproduce the evidence

Run from the checkout root with Python 3.11 or later. The three commands
need only the standard library and the checkout. Keep the trusted digest
separate from the candidate under test.

```sh
set -eu
out=${out:-results/four-site-xx}
mkdir -p "$out"
pin=1f84d6c6c38fb3e0837ebfc81356380759df816bc73622198de2f512fadc8431
python -I -B -S scripts/four_site_measurement.py export > "$out/candidate.json"
python -I -B -S scripts/four_site_measurement.py check "$out/candidate.json" --digest "$pin" > "$out/inspection.json"
python -I -B -S scripts/four_site_measurement.py inspect "$out/candidate.json" "$out/inspection.json" --digest "$pin"
```

Only `export` reads the [saved candidate](../../../examples/logical/css_4_2_2_xx.json).
The pin covers all 169,580 bytes. The [reader](../../../scripts/four_site_checks/reader.py)
rebuilds the 170,922-byte inspection, whose SHA-256 is
`5f4eb890f21c87bbd43885c9a8ed8910c550c81d383eedd480eba1ed6642c2bb`.
The last command recomputes the inspection and compares the entire file
before returning `checked` and the two file digests. A digest binds bytes
and cannot authenticate the supplied provenance. Independent review should
confirm the published pin against the source and the calculations below.

## Four input ports

Write the port order as a,b,c,d. The first two ports occupy block A,
the other two block B. Within one block the checks are +XXXX and +ZZZZ.
The paired X representatives have supports 03 and 13 in this order.
The Z representatives have supports 13 and 03. Site 0 is the low mask
bit and the leftmost letter of a physical Pauli label. Block B adds 4
to every local site. The reader imports the complete
`qeclang.logical_frame.v1` record and checks the ranks, pairing and
ordered representatives. A simultaneous permutation of the pairs would
preserve pairing and change the meaning of the input.

Start on sites 0,1,4,5 with 2,3,6,7 and meter 8 in zero. Within each
block apply CX(0,3), CX(1,3), H(2), CX(2,0), CX(2,1), CX(2,3).
The two equally weighted words for input uv are

```text
(u ⊕ l, v ⊕ l, l, u ⊕ v ⊕ l)     for l = 0,1.
```

Auxiliary Z on 2 and 3 maps to the X and Z checks respectively.
Input X on 0 and 1 maps to X03 and X13. Input Z maps to Z02 and Z12,
each differing from its frame representative by the positive Z check.

On A the four physical S gates implement W with diagonal (1,−1,−1,−1)
in logical order 00,01,10,11. Both words for each input have the same
phase. W sends Xa to −Xa Zb and Xb to −Za Xb. The first image has
physical label +YIIY within A. In the convention i^p X^x Z^z, Y = iXZ,
so two physical Y factors contribute a minus sign to the XZ product.
The reader checks each signed image and the composition with encoding.
The inverse physical sequence uses S† in reverse order even though the
logical diagonal is self-inverse.

## Measurement and feedback

Each interval is half open. Durations are serial abstract slots.
Initial inputs are given at slot zero.

| Interval | Operation |
| --- | --- |
| [0,11), [11,22) | Encode A then B |
| [22,26) | Apply S on 0,1,2,3 |
| [26,27) | H on 8 |
| [27,35) | CX controlled by 8, targeting 0,3,4,7 in order |
| [35,36) | H on 8 |
| [36,39) | Measure Z on 8 into s, discard 8 |
| [39,41) | Wait for s |
| s = 0 | No correction, ready at 41 |
| s = 1 | S on 5,5,7,7 in [41,45), ready at 45 |

At the entrance to the meter circuit, Z8 pulls back to `+XIIXXIIXZ`.
The initial meter contributes +1. Thus P = Xa Xc = X0347 has eigenvalue
t = (−1)^s. Pulling all the way back through W and encoding gives
`-XZIZXIIIZ`, which acts as −Xa Zb Xc on the bare ports with the
specified zero inputs. Conflating the two times would lose a sign and
the dependence on b.

The four checks with tP have rank 5 on eight retained sites. The fixed
output coordinates are taken **after W**, in order R,b,d.

| Port | X | Z | Y = iXZ |
| --- | --- | --- | --- |
| R | Xa | Za Zc | Ya Zc |
| b | Xb | Zb | Yb |
| d | Xd | Zd | Yd |

The checks and six X/Z axes have binary rank 11. Each pair anticommutes,
and distinct ports commute. In the odd branch the four conditional gates
apply Zc exactly once. This anticommutes with P and preserves all six
axes. Both paths finish in the positive P sector with no pending correction.
The classical bit s survives. Applying Za instead also restores positive
P but would reverse the remaining X and Y on R.

## Reading the truth table

Each input letter ranges over `0,1,+,i` in this order, with d varying
fastest. The last two letters denote the positive X and Y eigenstates.
Their four one-qubit projectors span the Hermitian operators. The 256
product inputs therefore suffice to test the linear, unnormalized
branch maps when the conditional moments are multiplied by their probabilities.

Each `truth` row has `input` and two ordered `branches`. The probability
is a reduced integer pair. A zero-probability outcome retains its place
with null `before` and `after`. Every other array begins with the P
eigenvalue followed by all 64 Pauli means in R,b,d order, with alphabet
I,X,Y,Z and d varying fastest. For example XZI is entry 29 counting P
as entry 0. Entry 1 is always the identity mean +1.

| Input | s = 0 | s = 1 |
| --- | --- | --- |
| `0000` | 1/2, +Z on R | 1/2, +Z on R |
| `+0+0` | impossible | 1, −X on R |
| `+1+0` | 1, +X on R | impossible |
| `00i0` | 1/2, +Y on R | 1/2, −Y on R |
| `++00` | 1/2, XZ = ZX = −1 and YY = +1 on R,b | same |
| `i+i+` | 1/2, ZZ = +1, XY = YX = −1 on R,b | 1/2, ZZ = −1, XY = −1, YX = +1 |

Exactly eight inputs are deterministic. The other 248 split equally.
Among 512 positions there are 504 conditional states. Each has eight
nonzero Pauli means including the identity. The [branch checks](../../../scripts/four_site_checks/branches.py)
verify signed dependence and rank 8 of the complete conditional state
generators, before and after correction.

* Signed projection pulls P, Q and PQ back to the product input.
  With μ the resulting mean, the probability is (1+tμ(P))/2 and the
  conditional mean of Q is (μ(Q)+tμ(PQ))/(1+tμ(P)) when defined.
* Exact integer pairs represent amplitudes with common factors suppressed.
  If v is the data vector before the meter gates, projection must give
  v[x] + t v[x XOR 153] for every data word x. The two meter Hadamards
  contribute a common divisor of 2. Squared norms therefore use 4 times
  the initial data norm squared as denominator. Factoring out the fixed
  meter bit leaves the pure data vector. Both methods must agree exactly.

## Contract and limits

`qeclang.four_site_xx.v1` and `qeclang.four_site_xx.inspection.v1` use
closed `schema,body,sha256` envelopes. The inner digest covers schema and
body together, in compact sorted-key ASCII JSON without a final newline.
The candidate binds source, program, program digest and truth table.
The inspection adds the signed action, instrument and recomputed checks.

Both snapshots undergo bounded structural checks before physical replay.
The candidate and inspection caps are 400,000 and 500,000 bytes and
100,000 and 120,000 JSON items including keys. Both limit depth to 20,
strings to 256 characters and integer magnitudes to 32 bits. Each check
or inspection reserves 38,010,880 structural units, including empty
outcomes. A single `--max-work` sets a ceiling up to the default
40,000,000. Only ASCII decimal digits are accepted, including leading
zeros. The work bound does not set a wall-clock or process memory limit.

Malformed data, unsupported versions or gates, invalid claims, budget
exhaustion, timeouts, I/O and unexpected errors have separate diagnostics.
Evidence commands exit 1 on rejection. Before delivery stdout stays empty.
Check the exit status and discard any partial bytes after a delivery error.
No failed check issues a partial mathematical conclusion.

This fixed ideal circuit addresses neither physical surgery nor noisy
or fault-tolerant execution. It uses no external merge, decoder, magic
supply, calibration or hardware timing model.
