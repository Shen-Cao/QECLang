# Checking and transporting distance claims

[Documentation](../README.md) / [Workflows](README.md)

A logical witness bounds distance from above. A complete exclusion bounds
it from below. The [workflow operations](programs.md#distance-and-witnesses)
keep those premises attached to the code and the sector they describe.

## Deriving exact distance claims from explicit premises

A raw search report remains a producer assertion to the reader. `css.exclude`
checks low weights using exact syndrome classes and explicit stabilizer
memberships. Requests through one or two use v1. Weight three uses the v2
column-triple criterion. Higher weights use the [v3 half-support proof](../analysis/distance/half_support.md).
A successful exclusion says that
all centralizing words through the requested weight are trivial. A verified
upper witness in the same sector and presentation establishes existence.
`css.combine_distance` intersects those two pieces of evidence. If the bounds
meet, the reader can independently issue an exact `sector_distance` claim.
`css.full_distance` takes the minimum of the two sector lower bounds and of the
two sector upper bounds, after both premises were checked on the same code.
Those endpoints can meet even if only one sector's distance is known exactly.

When only an upper witness is available, `css.witness_distance` checks the
operator and its separating dual. Their odd pairing proves the operator has
positive weight. A weight-one witness therefore establishes exact distance
one in its sector. For a heavier witness the lower bound is one. The inspector
records the witness digest as the premise and charges one certificate check.

The [Steane example](../../examples/programs/exact_steane.json) makes both
sector requests with zero enumeration allowance. Its raw distance outputs
provide upper witnesses. The separate exclusions provide the missing lower
premises. The inspector can certify physical distance three from the combined
results. The [32-qubit toric example](../../examples/programs/exact_toric_4.json)
uses the same operations with weight-three exclusions and weight-four upper
witnesses in both sectors. See [low-weight certificates](../analysis/distance/low_weight.md) for
the assumptions, degenerate cases and resource budgets.

## Reusing evidence after changing check generators

For each CSS sector, write S and T for the source and target check matrices.
The forward and reverse maps must satisfy `T = A S` and `S = B T` over GF(2).
Together these identities prove equality of the positive stabilizer groups on
the same physical coordinates. Physical syndromes satisfy `s_target = A s_source`
and `s_source = B s_target`. Redundant checks restrict possible syndromes, so
A and B need not be inverse on arbitrary bit strings. The checker requires the
original and rebound logical operator **and dual** to be identical physical
words, and validates both certificates against their own presentations.

Adding a redundant check can change the Tanner graph, decoder messages,
syndrome width, measurement schedule, and circuit fault propagation. The
workflow reuses the logical upper bound. Its verification does not transfer a
logical-error-rate measurement, a scheduling claim or an exact-distance label.
Import, row-map verification, and rebinding are mandatory under either optional
relation-check policy. The checker accounts for supplied map incidences under
`max_row_map_work`. Deriving coefficient maps with a linear solve is an explicit
host operation and lies outside the interpreter. See [archive reuse](archive/witness.md).

## Transporting a checked finite distance interval

The [sparse branch certificate](../analysis/distance/syndrome_branch.md) is also an `exclusion`
artifact. Imported branch evidence and evidence from `css.exclude_sparse`
use the same interval joins and archive operations. The reader checks the
declared site permutations against the ordered source's X and Z row
multisets and regenerates coverage under its own work allowance.

`css.import_exclusion` takes a positive CSS presentation and a complete
low-weight exclusion record. Its optional `origin` names a bundle and node.
Import verifies the actual memberships against that source even if the program
requests no optional relation checks. Verification has its own work allowance,
so a program can admit an existing proof with zero producer steps and zero
basis-construction allowance.

`css.transport_distance` takes source and target CSS presentations and a checked
source `distance_claim`. It accepts an explicit qubit permutation or two-way
X/Z generator maps. Both are physical Hamming isometries in their declared
coordinates and preserve the relevant logical quotient. Consequently an
established interval retains the same endpoints on the target. A reader also
checks the source interval's premises; a pair of integers presented as an
input assertion cannot establish a distance. X, Z, and full Pauli scopes are
distinct. Neither a general quasi-isomorphism nor a decoder comparison supplies
this transport theorem.

The [distance reuse workflow](archive/distance.md) rebuilds source premises from
an archived sector or full-distance join. It allows a second process to verify
the transformed result without rerunning either distance enumeration or the
producer's low-weight proof construction. Origin metadata identifies where to
look for the evidence. Scientific inspection validates the supplied evidence
under the reader's own policy.
