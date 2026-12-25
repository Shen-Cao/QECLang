# Ordered CSS comparison with qldpc 0.5.0

[Documentation](../../README.md) / [Analysis](../README.md) / [Reference codes](README.md)

Use this comparison for small positive binary CSS codes. Each row compares
a direct call, the ordered adapter and a local distance search. A second
group compares four independent constructors. For a portable example see
[Steane observations and proofs](../../workflows/backend-evidence.md#steane-observations-and-proofs).

## Isolate the release

The [existing adapter](qldpc_adapter.md) and project extra still select
0.4.1. Install the [separate requirements](../../../constraints/qldpc-0.5.0.txt)
in a fresh CPython 3.12 environment. Run from the checkout on Linux.

```sh
python3.12 -m venv build/venv-050
. build/venv-050/bin/activate
python -m pip install -r constraints/qldpc-0.5.0.txt
python -m pip check
export PYTHONPATH="$PWD/src"
export OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 OMP_NUM_THREADS=1
export NUMBA_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
export NUMBA_CACHE_DIR="$VIRTUAL_ENV/numba-cache"
export MPLCONFIGDIR="$VIRTUAL_ENV/matplotlib"
python scripts/compare_qldpc_050.py --timeout-ms 60000 > build/comparison.jsonl
python -m pytest -q tests/test_qldpc_050.py
```

Only qldpc has a runtime version gate. The adapter checks both its installed
distribution and its imported module against exactly 0.5.0. Treat a run
in a different environment as a probe. Before qualifying a release, check
all installed versions against the separate requirements, review the tests
and inspect every comparison row. A successful row establishes the checked
mathematical agreement. It cannot authenticate the worker, the reported
library versions or the timing measurements. The [interoperability workflow](../../../.github/workflows/interop.yml)
defines separate 0.4.1 and locked 0.5.0 jobs. A local run supplies evidence
only for its recorded environment. Check hosted logs separately.

Qualify every patch separately. The tested
constructor environment uses galois 0.4.11. With galois 0.5.1 the HGP and
unrotated toric constructors raised a type error mixing GF(2) with a NumPy
array. The comparison reports the failed row and exits nonzero. It never
substitutes a local constructor. To compare with 0.4.1, run the
[original script](qldpc_comparison.md) with `--max-n 18` in its own
environment and align by case and kind.

## Exchange and observation

```python
from qeclang.catalog.references import build_reference
from qeclang.interop import qldpc_050 as bridge

source = build_reference("hgp_open_2_3")
raw = bridge.to_qldpc(source)
received = bridge.from_qldpc(raw)
assert bridge.packed(source) == bridge.packed(received)
x, z = [bridge.observe(received, s) for s in ("x", "z")]
assert (x["value"], z["value"]) == (3, 2)
```

Use trusted live objects with exclusive access during conversion. A getter
may execute code before it exposes an array. The import copies integer
buffers of the exact GF(2) class and checks each entry before packing.
Physical column i becomes bit i. Row order, multiplicity, zero rows,
zero-length axes and X/Z labels survive. The bridge rejects inconsistent
widths, noncommutation, recognized sign or phase extensions and gauge
codes. It discards hints, cached dimensions, logical frames and layouts.

Each sector starts with a fresh base CSSCode, without an equality promise.
The adapter checks rank, dimension and known distance before calling
`get_distance_exact` with an explicit Pauli, `method="brute_force"` and
`cutoff=0`. A precomputed answer at positive k stops that observation.
For positive k it also checks one candidate logical pair by syndrome and
odd pairing. Its weight need not be minimal. A joint backend search is
outside this interface.

| Observation | Interpretation |
| --- | --- |
| Fresh exact call, cutoff 0 or 1, or result above cutoff | `producer_exact` |
| Fresh exact call with cutoff above 1 and result at or below cutoff | `producer_upper` |
| Known value, reused upper bound, subclass or formula | `unverified_hint` |
| Bound call with observed positive trials, supported backend and no reused answer | At most `producer_upper` |
| Initial n without trials, ambiguous entry or unknown bound guarantee | `estimate`, no witness |
| CSS `NO_DISTANCE` with locally verified k = 0 | `null`, `no_logicals` |

`classify` describes diagnostic probes using caller-supplied provenance.
Pass `entry="exact"` for `get_distance_exact` and `entry="bound"` for
`get_distance_bound`. When the entry is omitted, the classifier recognizes
methods exclusive to the exact API, such as `brute_force` without trials.
In particular, `auto` and `trials=None` can describe either entry.
An omitted ambiguous entry gives no exact claim. The resolved method for
`auto` always remains unknown.

Supply the pre-call exact value as `known`. For bounds, pass
`known_bound=None` only after checking the separate upper-bound cache
was empty. Omit it for an unobserved cache. A call with `trials=None`
may return that cached bound without a single trial. `cache_hit` is
unknown (JSON null) when reuse cannot be determined, including a fresh
trial tying a prior bound. Pass `actual_trials` only for observed counts.
The classifier records zero for a known immediate return and otherwise
leaves unobserved counts null. It never derives a positive count from
the request. A scalar never establishes a checked upper bound.
The fault-distance sentinel concerns undetected flips in a circuit model.
An unexpected CSS sentinel, ordinary NaN or invalid scalar fails validation.

## Reading the comparison

The [driver](../../../scripts/compare_qldpc_050.py) uses one process per
case with a 65,536-byte combined stdout and stderr limit. Only stdout
carries protocol data. Any stderr on an otherwise successful exit invalidates
the response. Public failure reasons use fixed labels and include the exit
code for abnormal exits. Keep raw worker diagnostics private.
The deadline (1 to 300,000 ms) covers startup through response admission.
The host checks the same monotonic deadline after pipe reads, after process
exit and before starting the local checks. Late responses yield only a
timeout. Local mathematical checks after admission have their own work limits.
The driver makes one attempt, with no automatic retry or method change.
Each same-input process measures one first and five subsequent pairs of
sector calls per path, alternating the order. Times include conversion
and differ in validation work. They do not isolate solver speed.

`Limits` bounds each axis at 64 and n at 18. The element proxy is
`(mX + mZ)n + mX mZ`, with the larger input item size for bytes.
The default caps are 1,000,000 elements and 8,000,000 bytes. For each
sector of rank r the search allowance is at most 65,536 combinations,
using `(2**k - 1) * 2**r`. The local search allows 100,000 candidates per
sector. For family comparisons, `compare(..., max_map_bits=1000000)`
sets a separate host limit for producing row maps. For source and target
row counts s and t, sum `3*n*(s+t+2) + 2*s*t` over the two sectors.
The host reserves the expected shapes before launch and checks the actual
shapes again on receipt. For Steane the matrix proxy is 51 elements and
the maps require 372 bits. Insufficient space gives `budget_exhausted`.
These limits exclude import, JIT and library workspace. Only the
driver imposes a process deadline. It provides no OS memory sandbox.

A `matched` row retains ordered input and readbacks, ranks, k, individual
sector results, call metadata, local bounds and any local witnesses.
The 14 cases include the 18-site torus and two undefined distances.
A `verified_relation` row checks a physical site map and generator
expressions in both directions in each sector. Steane uses identity
sites and reversed generators. The rectangular repetition product,
unrotated two-by-two torus and six-site bicycle use identity sites too.
These relations say nothing about measurement schedules.

A timeout, missing dependency, wrong version, excessive payload or
malformed response supplies no verified result. A conflicting observation
is quarantined. Inspect failed rows before using any part of the output.
Keep the previous release or use ordered data exchange for unsupported
cases. The JSON lines are comparison records, separate from workflow
replay and from the portable Steane profile.
