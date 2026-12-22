# Checking external logical candidates

[Documentation](../README.md) / [Workflows](README.md)

A backend can supply a useful logical operator even when its search
history is unavailable. Keep the ordered input separately. The offline
reader tests the candidate and its dual on that input. It can also check
a local exclusion of low weights. The backend's distance number stays
in `reported`.

## Export a six-site example

Run from the repository root in the [isolated qldpc 0.5.0 environment](../analysis/catalog/qldpc_050.md#isolate-the-release).
The exporter uses the pinned adapter and the public `CSSCode` methods.
Only the exporter needs the optional package.

```sh
mkdir -p build/candidates
PYTHONPATH=src python -B - <<'PY'
from pathlib import Path
from qeclang.evidence import canonical_bytes
from qeclang.evidence.scalar_gb import scalar_gb
from qeclang.interop.qldpc_candidates import export_candidates

source = scalar_gb(3, [0, 1], [0, 1], source="six-site")
bundle = export_candidates(source, stage="S2")
assert bundle["status"] == "completed", bundle["status"]
Path("build/candidates/six.json").write_bytes(canonical_bytes(bundle))
PY
```

Read the package without site packages. The host supplies the expected
source and stage independently. For files from another party, bound the
read before parsing and pass the original bytes to detect duplicate keys.

```sh
python -I -B -S - <<'PY'
import sys
sys.path.insert(0, "src")
from qeclang.evidence.scalar_gb import scalar_gb
from qeclang.interop.qldpc_candidates import read_candidates

source = scalar_gb(3, [0, 1], [0, 1], source="six-site")
with open("build/candidates/six.json", "rb") as stream:
    result = read_candidates(stream.read(65537), source=source, stage="S2")
assert result["status"] == "checked"
assert result["predicates"]["full"] == {"lower": 2, "upper": 2, "exact": 2}
assert not {"qldpc", "numpy", "galois", "scipy", "numba"}.intersection(sys.modules)
PY
```

## What the scalar lift retains

`qeclang.scalar-gb.v1` describes a positive generalized bicycle code in
the monomial basis of GF(2)[Cℓ]. Its finite domain is ℓ in {3, 7}.
Each raw seed is a list of at most 2ℓ integer residues from 0 through
ℓ−1. Repeated terms cancel in pairs. The original lists, source label,
order, domain, action, involution and block layout remain in the
expression even when several expressions give the same checks.

`expand_gb(expression)` specializes two scalar Laurent entries with the
[cyclic lift family](../constructions/families.md) and lowers the resulting
lifted product. It retains the expression, specialized supports, column
coordinates, check sites and supports, and packed `css`. An ordered matrix
alone would lose the seed history. Physical column i is bit i. The VV sites
occupy the first block and CC sites the second. For each row r in residue
order, the first block uses addition and the second uses negation of the
seed exponents. Reduce each site modulo ℓ before adding the block offset.

| Sector | VV columns | CC columns |
| --- | --- | --- |
| X | (r + a) mod ℓ for a in A | ℓ + ((r − b) mod ℓ) for b in B |
| Z | (r + b) mod ℓ for b in B | ℓ + ((r − a) mod ℓ) for a in A |

This convention gives X = [A, Bᵀ] and Z = [B, Aᵀ]. The separate
`bicycle(a, b)` constructor uses [A, B] and [Bᵀ, Aᵀ]. To match the
scalar lift call `bicycle(a, b.involution())`. Passing the inverted seed
back into the scalar lift can change the checks. If the support of B is
invariant under inversion, the checks stay the same. For example, at
order 3, [1, 2] and [2, 1] give identical checks but distinct raw pins.

`verify_gb(expression, expansion)` reconstructs every coordinate from
the pinned raw terms by counting parity and applying the table. It
checks the complete ordered expansion and commutation. A row permutation
or an equivalent generating set cannot repair a mismatch.

| ℓ | A | B | First X support | First Z support |
| --- | --- | --- | --- | --- |
| 3 | 0,1 | 0,1 | 0,1,3,5 | 0,1,3,5 |
| 7 | 0,1,3 | 0,2 | 0,1,3,7,12 | 0,2,7,11,13 |

The 14-site example permits expansion and ordered matrix exchange only.
The [backend evidence reader](backend-evidence.md) retains its 12-site
limit. This construction check makes no distance claim.

## Read the nodes separately

For an existing CSS code use `ordered_css(css, source="sample-id")`
from `qeclang.interop.qldpc_candidates` to create a
`qeclang.ordered-css.v1` pin. Keep the explicit width, both ordered row
lists, duplicates and zero rows. The source label should distinguish
models and samples. For example, use the following input with the same
export and read calls, choosing the expected stage at each end.

```python
from qeclang.interop.qldpc_candidates import ordered_css

source = ordered_css({"n": 7, "hx": [85, 102, 120], "hz": [85, 102, 120]},
                     source="steane")
```

| Stage | Included nodes | Checked Steane distance |
| --- | --- | --- |
| S0 | Scalar X | None. The reported 3 is an observation. |
| S1 | Scalar X and external X with Z dual | X in [1, 3]. The lower endpoint is trivial. |
| S2 | Scalar X and Z, external pairs in both sectors and a local reference record | X, Z and full code in [3, 3] after checking both layers in both sectors. |

A completed `qeclang.qldpc.candidates.v1` package contains the source,
expansion (null for literals), stage, status, timeout in milliseconds,
environment and exactly the requested nodes. Each includes an existing
backend request and record. Foreign nodes also carry call data. The reader
recreates the requests from the host pin, binds every node to its digest
and requires the identity row map. Each record goes through
`qeclang.evidence.inspect`. Inspect `checks` for the separate reports,
including trusted assumptions and unchecked dependencies. The top-level
`predicates` projects only distance bounds. The reader never consumes a
saved verdict.

- Each scalar uses a fresh generic object, an empty known-distance cache
  and `get_distance_exact` with the requested sector, `brute_force` and
  cutoff zero. A number alone supplies no witness or exclusion.
- A separate fresh object returns `get_logical_ops(recompute=True)`.
  The exporter checks the GF(2) integer array of shape (2k, 2n), copies
  its entries, checks purity and pairs X row i with Z row k+i. For each
  requested sector it selects a lightest returned row and its corresponding
  dual. The two selections can use different indices. The reader checks
  the selected row bindings, both commutations, odd pairing and physical
  weight. Only the selected pairs are certified. Other rows, basis
  completeness and optimality remain unchecked.
- The reference node searches through weight two or the code width if
  smaller. The reader independently enumerates complete layers below
  each witness. It intersects verified upper bounds and uses the local
  exclusion for the lower bound. Full bounds take the minimum across
  sectors on each side. A missing layer or bad count can leave only an
  upper bound. A verified weight-one logical already attains the trivial
  lower bound at the pair node. The S2 summary can be weaker than a node
  verdict. For example, if the local X proof is missing, the summary
  keeps only the X upper bound even when `checks["pair"]` proves X = 1.

## Limits and failures

The [ordered adapter limits](../analysis/catalog/qldpc_050.md#reading-the-comparison)
and [backend admission limits](backend-evidence.md#pin-the-input-and-the-question)
apply. The entire package must fit the bounded JSON input. The exporter
requires positive k. The in-process `timeout_ms` defaults to 60,000 and
can only be reduced. One monotonic deadline covers the attempt. The
exporter checks it between planning, dependency loading, version reads,
object construction, cache queries, solver calls and ordered readback,
and again before returning a completed package. Once a check detects
expiry, the exporter discards all nodes and returns `timeout`. These
checks are cooperative. They cannot interrupt a running library call,
make the check and dispatch atomic or enforce an OS memory limit.

Invalid host requests raise before execution. The exporter reports
`dependency_missing` when Python raises `ModuleNotFoundError` (including
`PackageNotFoundError`) directly or as the explicit cause of an
`ImportError`. Other import failures, including permission errors loading
an installed native extension, give `backend_error`. The exporter does
not infer the cause from exception messages.

Every environment version must be a nonempty string with at least one
non-whitespace character. Only an observed incompatible qldpc release
gives `version_mismatch`. An unreadable package file or a missing or blank
version label in a discovered distribution gives `backend_error`. This
applies during loading, conversion and ordered readback. A
`TimeoutError` takes precedence and gives `timeout`. Failed attempts omit
the environment, all nodes, exception text and file paths. The reader
issues no bounds for them.

These outcomes assume the default Python warning policy. Promoting
metadata deprecation warnings to exceptions can interrupt export before
a package is returned. If the initial import cached an invalid module
version, start a fresh process after restoring access. The exporter
neither clears the module cache nor retries the request.

The reader has its own shared `max_work` budget. Each node costs one
unit plus 2ⁿ−1 for each sector requiring a nonempty exclusion scan.
Steane S2 needs 258 units. An insufficient budget, a damaged binding or
a missing dual leaves no issued predicates. Only an external scalar
outside the checked interval triggers `quarantined`, with the two accounts
in `reported` and `independent_bounds`. The local reference record's
optional `reported` values remain unchecked and play no part in that
comparison. Producer identity, runtime, cache history and actual execution
remain unauthenticated even when all mathematics checks out.

This format is separate from the [earlier Steane packages](backend-evidence.md#steane-observations-and-proofs)
and [workflow programs](programs.md). It introduces no program operations.
Row order matters for requests and syndrome coordinates. See
[generator equivalence](distance.md#reusing-evidence-after-changing-check-generators)
before transferring mathematical evidence. A generator relation supplies
no measurement schedule or decoder guarantee.
