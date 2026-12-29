# Lean certificate checkers

This standalone Lean 4 project checks binary rank, CSS witnesses and
decoding certificates. The toolchain is pinned in `lean-toolchain`.
The project uses no external Lake packages or Mathlib.

From the repository root:

```sh
python scripts/check_formal.py
```

Or from this directory:

```sh
lake build
lake exe certificate_fixtures
lake env lean Audit.lean
```

The executable runs concrete fixtures. Build products and the empty
generated Lake manifest are ignored.

The [binary rank checker](../docs/workflows/formal/rank.md) proves the
row rank of the supplied source from a factorization and two one-sided
inverses, including empty dimensions. The v1 rank record requires a
separately supplied source matrix.

The [parity checker](../docs/workflows/formal/parity.md) proves row-span
nonmembership and zero CSS-sector syndrome. `scripts/verify_lean_witness.py`
separately validates Python JSON certificates and replays bounded Boolean
literals in Lean. Its Python translation remains outside the formal proof.

`scripts/verify_lean_exclusion.py` checks small v3 lower-bound certificates
against an independent Lean enumeration. The universal support-splitting
theorem and the finite replay have distinct costs. [Reproduction and limits](../docs/workflows/formal/exclusion.md).

The [coverage checker](../docs/workflows/formal/coverage.md) proves the soundness
of whole-node and individual-child exclusions in a binary decoder search.
Its literal bridge checks real residual states at width 126.

The [minimum correction checker](../docs/decoding/minimum/correction.md) verifies
the candidate syndrome and a global binary minimum bound from prices and
an optional parity witness. The literal bridge preserves all ordered rows.
The [redundant-check extension](../docs/decoding/minimum/redundant.md) transfers
minimum proofs back through explicit XOR equations.
