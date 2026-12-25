# Check a Steane encoder and signed logical ports

[Documentation](../../README.md) / [Experiments](../README.md) / [Logical interfaces](README.md)

A logical Z before the encoder leaves logical zero unchanged but changes
the relative sign of the two logical amplitudes. A known-state test would
miss this error. The [reader](../../../scripts/port_checks/reader.py)
checks both X and Z on every input, including their signs.

## Run from the checkout

Supply each option once. Repeating `--digest` or `--max-gates` takes the
last value, so keep the trusted pin separate and never append untrusted
arguments. The checked write contract covers `export`, `check` and
`inspect`. Ordinary `--help` output carries no evidence.

The saved gate lists, verifier and readback use only Python and the
checkout. Run the following in a shell with `sha256sum`. The pin below
is the SHA-256 of the complete example candidate, including its envelope.

```sh
set -eu
out=${out:-results/ports}
mkdir -p "$out"
ports() { python -I -B -S scripts/logical_ports.py "$@"; }
pin=dad9cfe9746b9ca470055a67b8e3149373b6a6d9f87a83035e79714be9ee8e6b
ports export > "$out/candidate.json"
ports check "$out/candidate.json" --digest "$pin" > "$out/inspection.json"
ports inspect "$out/candidate.json" "$out/inspection.json" --digest "$pin"
```

To reproduce the external call in an existing qldpc 0.5.0 and Stim
1.16.0 environment, continue in the same shell with site packages
enabled for export only.

```sh
python -I -B scripts/logical_ports.py export --external > "$out/live.json"
sha256sum "$out/live.json"
cmp "$out/candidate.json" "$out/live.json"
```

The [candidate exporter](../../../scripts/port_checks/candidate.py)
constructs a generic CSSCode from the ordered binary rows. It calls
`qldpc.circuits.get_encoding_circuit(code, only_zero=False)` and
`qldpc.circuits.get_transversal_s(code, validate=True)`. Grouped Stim
targets are split in order into single sites or ordered pairs. No
tableau enters the evidence. The default export replays those saved
instructions. The H and CX lists are hand specified, one H per site
and one CX from each site to its counterpart in the next block.
For another candidate keep the fixed interface and store a separate
trusted digest. Recomputing a digest after editing a file cannot recover
its original identity. The reported producer and versions are declarations.

## Code and ports

The ordered Steane checks in each sector have supports 0246, 1256 and
3456. Import of the `qeclang.logical_frame.v1` record verifies the rank
certificates, commutation and pairing. The default ordered representatives
are X and Z on sites 0,5,6. Bit zero is the least significant mask bit
and the leftmost label character. All sites retain their physical indices.

* The encoder takes one arbitrary qubit on wire 0 and six zero ancillas on
  1 through 6. Every output wire belongs to the encoded block. The second
  block shifts all sites by seven. In the two-block sequence the bare
  inputs are 0 and 7 and the other twelve wires start in zero.
* Each logical port identifies its logical index, ordered physical sites
  and frame digest. A bare input has a null frame. H and S act on port 0.
  CX controls port 0 and targets port 1. No wire is discarded or released.
* Every interface has a start, end, predecessor list, gate count and
  hash. Times are serial abstract slots. H, S and S_DAG use one each and
  CX uses two. The two encoders run consecutively in the example.
  These costs do not include placement, routing or error correction.

## What is proved

The [reader](../../../scripts/port_checks/reader.py) implements signed
conjugation and factorization directly. Both `check` and `inspect` run
offline without importing the candidate exporter, a separate action
module, qldpc, Stim or NumPy.

Signed replay uses
`i^phase X^x Z^z` with phase modulo four. For a Hermitian image the
phase minus the number of overlapping X and Z bits is zero or two
modulo four. This determines the sign in the Pauli label. In particular
Y is iXZ. The overall phase of a circuit is unobservable here.

Each auxiliary Z must map to an exact signed product of output check
generators. Their independent rank must be n−k. Together these checks
give equality of the encoded subspace and the target code space. For
a logical gate the same obligation applies to the original stabilizers.
The reader solves for a binary decomposition of each physical image,
then multiplies the signed representatives to check the full operator
identity. A witness lists zero-based stabilizer indices in block order,
X rows before Z rows. The remaining factor is the signed logical Pauli
lifted to the chosen frame. Rows of the symplectic matrix give images
in X then Z generator order, with the same order for columns. The reader
checks the commutation form as well as the individual actions.

| Operation | Gates | Slots | Signed logical images, X axes then Z axes |
| --- | ---: | ---: | --- |
| Encoder | 30 | 57 | +X, +Z |
| H | 7 | 7 | +Z, +X |
| S | 7 | 7 | +Y, +Z |
| CX | 7 | 14 | +XX, +IX, +ZI, +ZZ |
| Pair encoding, H, S, CX, H | 88 | 149 | +XI, +IX, −YX, +XZ |

The encoder maps input X to `+IIXIXXI`, differing from its frame
representative by stabilizer 0. Input Z maps to `+IZIZIZI`, with
stabilizers 3,4,5. Physical S on 0,2,4,6 and S_DAG on 1,3,5 take
the frame X to `-YIIIIYY`. This is **positive logical Y** because
i times the chosen logical X and Z product has that physical sign.

The sequence checks each port connection, substitutes signed logical
images in order, and compares the result with fresh conjugation through
the concatenated physical list. This proves the specified ideal isometry
on arbitrary logical inputs, including entangled inputs, up to a single
global phase. The [tests](../../../tests/test_logical_ports.py) also
compare computational-basis amplitudes and, when Stim is installed,
all signed physical images. If the port or sign check fails, there is
no arbitrary-input conclusion. Any known-state claim would require its
own evidence.

## Timing probe

A separate [three-site check](../memory/static_layouts.md#reproduce-the-checks)
measures Z on sites 0 and 2 as a parity, using ancilla 1. Its fixed
dependency chain runs R1 in [0,1), CX(0,1) in [1,3), CX(2,1) in [3,5)
and M1 in [5,8). The result goes to classical cell 0 and becomes available
at 8 + 2 = 10. READ is a zero-duration dependency use. Slot 9 is rejected,
10 through 64 are accepted. The event format is
`[id, operation, sites_or_cells, start, end, predecessor_ids]`.
The probe only checks this clock and these dependencies. No conditional
gate, measurement branch, joint logical measurement, success probability
or Pauli frame update is evaluated.

## Evidence contract and rejection

The [driver](../../../scripts/logical_ports.py) separates the untrusted
`qeclang.logical_ports.v1` candidate from the reader's
`qeclang.logical_ports.inspection.v1`. Each has `schema`, `body` and
`sha256` over the first two fields. Use compact sorted-key ASCII JSON
with escaped non-ASCII, array order preserved and no trailing newline.
The candidate binds the ordered code, frame, reported sources, gate
tables, ports, sequence and timing probe. Table hashes cover canonical
arrays of `[gate, site]` or `["CX", control, target]`. Check returns
the complete inspection. Inspect recomputes it from the pinned candidate
and compares exact bytes. Neither uses a submitted verdict as proof.

Only H, S, S_DAG and CX are admitted in the quantum lists. Extra targets,
garbage wires, controls on classical data, measurements and noise are
rejected. Input and inspection caps are 100,000 and 500,000 bytes,
12,000 and 60,000 JSON items, depth 20, strings of 256 characters and
64-bit integers. Each raw table has at most 128 gates. The replay budget
counts one visit per listed gate, including repeated uses in the full
sequence, independent of the number of Pauli generators. The four tables
total 51 gates, giving 139 visits with the sequence. Set `--max-gates`
on check or inspect to lower the default ceiling of 1024.

Malformed, unsupported or mathematically invalid data fail with
`malformed`, `unsupported` or `invalid_candidate`. Limits give
`budget_exhausted`. An interrupted or timed-out execution supplies no
proof of feasibility or infeasibility. Check process exit status and
discard partial output on failure. The gate budget does not constrain
wall time or process memory. No hardware, fault tolerance or noisy
performance guarantee follows from these checks.
