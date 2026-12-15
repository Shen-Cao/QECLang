# Half-support exclusion and toric distances five and six

[Documentation](../../README.md) / [Analysis](../README.md) / [Distance](README.md)

For `through >= 4`, low-weight exclusion uses `qeclang.low_weight.v3`. It retains the same source-bound membership/witness record structure, with a separate `b"qeclang.low_weight.v3\x00"` content-ID domain. The v1 and v2 criteria remain unchanged. The method applies to a binary CSS sector and can certify a bounded exclusion range; it is not a general efficient minimum-distance algorithm.

## Why splitting supports is sufficient

Let \(S\) be the same-sector stabilizer matrix and \(H\) the opposite check matrix. Set \(t_0=\min(t,n)\) and \(r=\lfloor t_0/2\rfloor\). Traverse supports by increasing weight, then lexicographic site tuple. Among all supports of weight at most \(r\), including the empty support, retain the first representative \(R_s\) for each **exact** syndrome \(s\). Every later support \(a\) in that bucket creates the nonzero membership obligation

\[
a+R_s\in\operatorname{row}S.
\]

If \(t_0\) is odd, also query every support of weight exactly \(r+1\) against that same table. A hit creates the same kind of obligation; these larger supports never become table representatives.

For even \(t_0=2r\), any zero-syndrome vector \(v\) of weight at most \(t_0\) can be split into disjoint supports \(a,b\), each of weight at most \(r\). They have the same syndrome, and

\[
v=a+b=(a+R_s)+(b+R_s).
\]

Each term is a checked stabilizer or zero when the support is itself the representative. For odd \(t_0=2r+1\), only the additional maximum-weight case needs a split of sizes \(r\) and \(r+1\); the larger-half query supplies the second term. Conversely, every emitted difference has zero syndrome and weight at most \(t_0\), so the obligations are necessary as well as sufficient.

This handles zero syndromes, repeated syndrome columns, overlapping halves, and low-weight stabilizers. V3 retains every nonzero odd-stage difference in traversal order, including duplicate or lower-weight differences. The reader expects that complete list; it does not silently omit rows because their weights are below the requested depth. Exclusion alone does not assert that a logical exists, and a `found` record remains an upper witness rather than a minimum-distance proof. A separate nontrivial upper witness is required for an exact finite distance; zero-logical codes remain a distinct case.

## Table, row, and work bounds

For nonempty physical spaces, the small-support visit count is
\(T_r=\sum_{j=0}^{r}\binom nj\). At most \(T_r\) exact syndrome representatives are stored. An odd depth adds \(\binom n{r+1}\) queries without enlarging the table. At most one nonzero proof row is emitted per nonempty visited support, giving the structural row bound
\(\sum_{j=1}^{\lceil t_0/2\rceil}\binom nj\). The implementation computes capped bounds rather than constructing enormous binomial totals during admission. The empty physical space is handled vacuously.

`max_bits` is shared by the input/incidence payload, current support/iterator buffers, growing syndrome table, producer basis, and retained proof. Each table entry reserves \(m_H+n+16\) proxy bits for its syndrome, representative mask, and minimum structure; proof rows reserve their own structure and coefficient payload. `max_indices` separately bounds the total generator references. Reservations are monotone while generators are suspended, so earlier buffers are not assumed to have been freed. `max_axis` bounds physical/check dimensions, and `max_steps` meters traversal, syndrome work, and proof operations.

These proxies exclude Python object overhead, hashing/bookkeeping, and elapsed time. Support counts still grow combinatorially. The producer and independent reader rebuild their own tables, use different support iterators/signature calculations, and may consume different work counts. A full table or exhausted quota yields no partial exclusion claim.

## One compact toric builder

[toric_distance_program.py](../../../examples/toric_distance_program.py) accepts only sides **5** and **6** and prints a data-only program. It specifies scalar seeds \(A=1+x\), \(B=1+y\) over \(C_L\times C_L\), then lowers them under the declared resource policy. No generated matrices or run records are tracked.

For both sides, the lowered ordered checks agree exactly with native `toric(L)`; no permutation is needed. The first \(L^2\) physical sites are the VV block, followed by the CC block, with the second cyclic coordinate varying fastest. The workflow inspector checks this lowering against the regular action.

The program requests exclusion through \(L-1\), obtains initial upper witnesses with `max_weight=0` and `max_candidates=0`, then combines both sectors and their full Pauli distance. Each exclusion node requests at most 10,000,000 producer steps. The following policy supplies separate cumulative production and verification allowances:

```sh
mkdir -p output/half-support
for side in 5 6; do
  python examples/toric_distance_program.py "$side" \
    > "output/half-support/toric-$side-program.json"
  qeclang run "output/half-support/toric-$side-program.json" --max-candidates 0 \
    --max-axis 128 --max-matrix-bits 2000000 --max-exclusion-bits 8000000 \
    --max-exclusion-steps 20000000 --max-exclusion-verify-steps 20000000 \
    --max-exclusion-indices 100000 --max-lift-comparison-units 100000 \
    > "output/half-support/toric-$side-run.json"
  qeclang run "output/half-support/toric-$side-program.json" \
    --inspect "output/half-support/toric-$side-run.json" \
    --max-axis 128 --max-matrix-bits 2000000 --max-exclusion-verify-steps 20000000 \
    --max-exclusion-indices 100000 --max-lift-comparison-units 100000 \
    > "output/half-support/toric-$side-inspection.json"
done
```

The execution table/proof cap is 8,000,000 proxy bits. In this CLI inspection path the native checker uses the reader's 2,000,000-bit artifact/matrix cap. Both fit these examples. Upper-basis preparation retains its separate default 8,000,000-bit ceiling; the two sectors share each cumulative work allowance.

## Checked results

The builder and package are recoverable from commit `1e86dc0` (native/workflow implementation `cc5a6f5`). Both runs completed and independently inspected as `checked`. They emitted exact X, Z, and full Pauli claims of five and six respectively. Separate bounded `certify_rank` records passed `verify_certificate_record`: the ranks are 24/24 for the 25-by-50 checks and 35/35 for the 36-by-72 checks, establishing \(k=2\). The distance workflow itself does not issue a dimension claim.

| Per-sector observation | Side 5, n=50, through=4 | Side 6, n=72, through=5 |
|---|---:|---:|
| Small supports visited, including empty | 1,276 | 2,629 |
| Additional large supports queried | 0 | 59,640 |
| Distinct small-table syndrome rows | 1,201 | 2,521 |
| Membership rows | 75 | 252 |
| Coefficient indices | 144 | 490 |
| Producer steps | 13,516 | 689,386 |
| Independent checker steps | 15,878 | 928,036 |

For side six, the small stage supplies 108 memberships and the odd stage another 144. The latter are weight-four differences and are retained even though the requested exclusion is through five. Table/obligation counts were independently regenerated from direct incidence-parity signatures.

Both workflows recorded **zero generic distance-search candidates**, but v3 deliberately enumerates half supports. This is not an enumeration-free result. Their total exclusion-production counts were 27,032 and 1,378,772; execution verification and independent inspection each used 31,756 and 1,856,072 respectively. Requested upper-basis proxies peaked at 25,100 and 51,984 bits. The retained canonical artifacts occupied 5,644 and 8,603 bytes. These are accounting observations, not peak-memory or timing claims.

An additional independent comparison covered 36 seeded small CSS cases of widths zero through eight, both sectors, and depths four, five, and six: **216 comparisons**. Explicit row-span closure and direct physical-word checks agreed with all producer results. The reader then verified every record with generic rank, row reduction, solving, nullspace, and membership routines disabled. Full weight-five enumeration on 72 qubits was not used as a validation shortcut; the two larger claims come from their checked lower/upper premises.

## A resource refusal retains only available evidence

Reducing the side-six production workspace to 16,384 proxy bits refuses growth of the shared half-support payload:

```sh
qeclang run output/half-support/toric-6-program.json --max-candidates 0 \
  --max-axis 128 --max-matrix-bits 2000000 --max-exclusion-steps 20000000 \
  --max-exclusion-bits 16384 > output/half-support/toric-6-refused.json
qeclang run output/half-support/toric-6-program.json \
  --inspect output/half-support/toric-6-refused.json --allow-prefix
```

The production record reported `budget_exhausted` after 720 charged steps, with no claim or partial memberships. The workflow stopped at `x_distance` with `evidence_unavailable` and exit status 2. Prefix inspection retained only a checked X upper bound of six; it did not produce an exclusion, exact sector distance, or full-distance claim. Historical expenditure and the claimed stop cause are not promoted to mathematical facts by prefix inspection.

These known finite toric instances demonstrate a checked combinatorial reduction and explicit refusal semantics. They are not new codes, a fault-tolerance result, a Lean proof of this Python implementation, or evidence that large-distance search is generally scalable.
