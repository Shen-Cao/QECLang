# Lifted-product programs

[Documentation](../README.md) / [Workflows](README.md)

Use a [lifted product](../constructions/families.md) to run symbolic
analysis before allocating binary matrices. The [operation table](programs.md#lifts-and-cyclic-proofs)
lists the inputs and outputs for each step.

## Parameters and binary expansion

`lift.literal` admits a canonical `qeclang.construction.v1` seed record. Its
static type includes the unexpanded blocklength. `lift.parameters` takes this
value and an explicit backend, `max_steps`, and `record_operations`. The `crt`,
`polynomial`, `abelian`, and `mixed-abelian` backends retain their respective
coefficient-domain requirements. An unsupported or exhausted rank analysis
returns its status with no logical count. Candidate enumeration and symbolic
arithmetic use separate additive counters. Symbolic preflight, source hashing and
artifact serialization fall outside the arithmetic counter. The charge on a
refusal is the arithmetic work already accepted by the kernel's meter.

Only `lift.css` requests binary expansion. It estimates shape and payload before
allocating the packed representation. When enabled and within the reader's or
executor's limits, its relation checker reconstructs each expected physical
incidence directly from the two seed translations, including inverse shifts in
the adjoint blocks. Equal rank and blocklength alone would miss a misplaced shift.
The extra check has its own `lift_comparison_units` proxy.

## Components and structural distance

`lift.cyclic_component` verifies the parent and component fingerprints, the
original exponents, the two seed origins, and the maximal common divisor
before returning the normalized lift. This check also runs with optional
relation checks disabled. Independent inspection reconstructs the component
and compares it with the returned artifact. It charges one relation check
and draws arithmetic work from `max_lift_comparison_units`. Its relation
record identifies the two constructions and the copy count. A certified
dimension on the child scales by that count and finite sector distances
carry over directly. [Direct-sum lowering and transport](../constructions/cyclic/direct_sum.md).

`lift.import_binomial_distance` accepts a
`qeclang.binomial_distance_certificate.v1` record for one cyclic factor and a
`qeclang.abelian_binomial_distance_certificate.v1` record for two or more
factors. Each binds to the exact input construction fingerprint. The checker
tests both basis vectors against every component congruence, verifies their
determinant and Gauss reduction, and computes the shortest Manhattan length
from the verified basis. For a product group it obtains the component count
independently as the gcd of the maximal minors of the group presentation
augmented by the two translation columns. For this
binary two-binomial family the resulting length gives both CSS sector distances.
The integer claim includes `n`, `k`, `rank_x`, `rank_z`, `d_x`, `d_z` and
`distance`. Execution performs these checks even with optional relation checks
disabled. The structural-distance artifact retains the certificate for replay.

Artifact decoding checks fixed-arity syntax and the reader's integer and
symbolic-site limits. Scientific inspection compares the artifact with its
import instruction, checks the arithmetic again on the input lift, and exposes
the instance predicate `structural_css_distance` on success. Each import uses
one reader certificate slot. Its arithmetic steps share the cumulative
`max_lift_comparison_units` allowance with lift-expansion comparisons. Program
integer limits apply during execution. Inspection uses the smaller integer
limit of its record and artifact policies. Packed-matrix budgets may be zero.
Evidence bundles can be published and retrieved with fresh inspection under
the receiving reader's limits.

For orders `[m1, ..., mr]`, program admission bounds the number of factors
(`max_group_factors`), each order (`max_cyclic_order`), their product
(`max_group_size`), and the symbolic blocklength (`max_symbolic_sites`).
The scalar blocklength is twice the product. The artifact reader sets its
own `max_lift_factors`, `max_lift_group_size` and `max_lift_sites` ceilings.
Archive readers can tighten the per-order bound through their program policy
as well. The two integer coordinates of a basis vector count steps along
the two translations and apply in every group factor.

## Check a symbolic rank trace

```sh
mkdir -p output
qeclang run examples/programs/cyclic_rank.json > output/cyclic-run.json
qeclang run examples/programs/cyclic_rank.json --inspect output/cyclic-run.json
```

The example uses a shared cyclic group of order six, which has repeated roots
over GF(2). Its twelve physical qubits have X and Z check ranks five each, hence
two logical qubits. For `backend="polynomial"` with `record_operations=true`, the
scientific inspector can replay the supplied elementary operations on both
symbolic checks and verify their diagonal gcd rank contributions without binary
lowering or rank production. The checked claim applies to this finite construction.
An untraced rank computation can still finish exactly under the producer's
semantics. Inspection lists that result under `unverified_parameter_nodes`.
CRT/character component rank metadata alone is insufficient for independent
rank certification in this dialect. No automatic backend fallback occurs.

Rank replay shares the source seed interpretation, symbolic check construction
and polynomial arithmetic with the implementation. The verifier independently
checks the elementary operations, their resulting diagonals, and the gcd/rank
identities. An explicit `lift.css` edge exercises a separate direct physical
incidence check. Neither verification step establishes a distance or an
asymptotic family claim.

See [prefix inspection](execution.md#inspecting-a-completed-prefix) for a
run where the rank proof survives a refused expansion.
