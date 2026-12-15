# Lean CSS certificates

This standalone Lean 4 project proves the soundness of a finite binary parity
checker for row-span nonmembership and zero CSS-sector syndrome. The toolchain is pinned in `lean-toolchain`;
there are no external Lake packages or Mathlib dependency.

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

See [the formal contract](../docs/workflows/formal/parity.md) for the theorem statements and
trusted boundary. Build products and the empty generated Lake manifest are
ignored. The executable runs concrete fixtures. `scripts/verify_lean_witness.py` separately
validates Python JSON certificates and replays bounded Boolean literals in Lean;
its Python translation remains outside the formal proof.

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
