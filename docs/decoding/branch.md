# Bounded syndrome decoding by support search

[Documentation](../README.md) / [Decoding](README.md)

[Trial 1,799](../experiments/order_63/decoding.md#where-the-decoder-failed) on the
distance-ten construction provides a concrete recovery problem. The BP
decoder recovered both X components, but the Z fallback proposed 24
flips and left a logical residual. The ordered syndromes alone suffice
to search for lighter corrections.

```sh
qeclang decode-syndrome examples/constructions/cyclic_126_30_10.json \
  --sx 0x12047144800a0ae8 --sz 0x1018d001004000 --max-weight 6
python -I -S scripts/order63_decoding/check_six.py
```

The first command solves Hz x = sz and Hx z = sx independently. The X
search visits three supports and returns sites 39 and 107. The Z search
visits 15 supports and returns 38, 39, 107, 110, 120 and 122. The union
has weight six. The CLI reports `logical_success: null` because the
syndrome alone does not specify the physical error.

The [separate checker](../../scripts/order63_decoding/check_six.py) uses
only the Python standard library. It regenerates the physical error,
checks the recorded OSD0 correction and its odd-pairing witness, and
computes **all** minimum corrections by a different algorithm. For
each weight w split the ordered support after its first floor(w/2)
sites. Sweep the smallest suffix site, retaining all prefixes strictly
before it in a syndrome table. Every support has exactly one such split.
Looking up the target XOR suffix syndrome enumerates all matches.
The Z search visits 946,372 halves with at most 302,621 stored prefixes.
The X and Z minima are both unique. Any joint Pauli of weight six must
use the unique Z support and an X submask of those six sites. Of all
64 submasks only the original X error satisfies Hz x = sz. The unique
lightest Pauli thus recovers the error exactly. This uniqueness argument
is specific to the example.

## What the search guarantees

`BranchDecoder(checks, max_weight=r, max_nodes=b)` accepts a binary
matrix in packed or sparse form and compiles packed row and column masks.
Call `decode(syndrome, fixed_mask=0, fixed_value=0)` for repeated queries.
Require `e & fixed_mask == fixed_value`. Fixed ones count toward r. The
result contains a status, visited node count, and a word and weight only
on success.

| Status | Meaning |
|---|---|
| `found` | A minimum Hamming weight solution of the pinned binary equations was found and rechecked. Other minima can exist. |
| `weight_limit` | No solution satisfies the pins and weight bound. An inconsistent syndrome gives the same result. |
| `budget_exhausted` | The node cap stopped the calculation. No exclusion or proposed word is returned. |

The CLI accepts positive CSS records or single-factor scalar cyclic
manifests. It requires hex syndromes with bit i for ordered check row i.
Search limits apply separately to each component. It reports both sector
outcomes and returns a combined correction only on two successes. A
construction budget failure stops before searching. The process exits
with zero on `found` and two otherwise.

## Search argument and cost

Subtract the syndrome of the pinned ones. Start iterative deepening at
the number of remaining violations divided by the maximum column weight,
rounded up. Each additional bit can satisfy at most that many checks.
When all columns have odd weight, syndrome parity determines support
parity, allowing every other depth to be skipped.

At a nonzero residual, each violated row needs at least one additional
eligible site. An empty row of choices excludes a completion. A greedy
packing of disjoint eligible rows lower-bounds the number of sites still
required. Pick the violated row with the fewest choices, breaking ties
by row order. Order its children by increasing residual weight and site
index. Assign a completion to the first child whose site it contains,
excluding that site in later siblings. This partitions all completions.
The first solution in the first feasible pass has minimum weight.

The search can take exponential time. One node is a visited support,
including the root of each depth pass. The cap spans all passes in a
call. Candidate ordering and scans of violated rows cost additional
work within a node. For m checks, n variables and maximum row weight w,
the packed payload allowance covers
`2*m*n + (r+1)*(2*n + m + w*n.bit_length())` bits for rows, columns and
the explicit search stack. Shape and incidence checks precede sparse
lowering. This proxy excludes the caller's inputs, Python overhead and
transient arithmetic and sorting storage.

The [differential tests](../../tests/test_branch_decoder_oracle.py)
enumerate all 1,235 binary matrices with each axis at most four and
area at most nine. Across both backends, every syndrome and every radius
give 75,034 queries. The oracle constructs each syndrome's full set of
minimum words and accepts any tied optimum. [Additional controls](../../tests/test_branch_decoding.py)
exercise pinned bits, sparse admission and a depth of 1,060.

## Additional coverage bound

Select `bound="coverage"` on `BranchDecoder`, `BPBranchDecoder` or
`CSSBPBranchDecoder`, or pass `--bound coverage` to `decode-syndrome`.
The default `packing` policy retains the existing candidate order and
search traces. Version-one [memory requests](../experiments/memory/receipts.md) use that
default. The [comparison on archived stalls](../experiments/order_63/coverage_decoding.md)
measures how often the stronger bound resolves a previous cutoff.

Let U contain the currently violated rows. Each eligible site j touches
c(j) of those rows. Give each row i a price equal to the reciprocal of
the largest c(j) among eligible sites touching i. An unavailable row
already closes the branch. Any one site now covers at most one unit of
price. Consequently the sum of prices lower-bounds the number of sites
needed. This is a feasible dual solution of the fractional set cover
problem obtained by relaxing the odd-parity demands to coverage.

The implementation counts up to five overlapping violated rows using
packed site masks. At five or more it bounds c(j) by D, the smaller of
the global maximum column weight and the number of violated checks.
Using the resulting smaller prices preserves the lower bound. The
possible denominators 1, 2, 3, 4 and D all divide 12D. The
[price calculation](../../src/qeclang/decoding/coverage_bound.py) therefore
uses integer arithmetic throughout.

If r sites remain and total price exceeds r, exclude the node. For a
candidate child j, sum only prices of rows untouched by j. A total above
r − 1 excludes this child. The sites of excluded siblings are still
forbidden in later siblings at exactly the original search positions.
This matters because changing the eligible lists could change which row
branches next. Coverage visits a subsequence of the original search
states and retains the first minimum in a tie. At a fixed node limit,
every previously completed answer is preserved.

With n variables, m checks and radius r, the additional packed allowance
is `5*(n+m) + m*m.bit_length() + (r+1)*n` bits. It includes the site
and row masks, violated row indices and a skipped-child mask per depth.
The [argument](../../report/sections/decoding/coverage.tex) gives a bound
on visited supports. Runtime depends on the extra work at each visit.
The [differential oracle](../../tests/test_branch_coverage_oracle.py)
checks all 1,028,401 syndrome, pinned-bit and radius combinations on
the 1,235 small matrices.

The [Lean coverage checker](../workflows/formal/coverage.md) proves the local
inequalities and verifies concrete node and child exclusions using
the actual 126-site example.

## Refining a stalled BP sector

```python
from qeclang.constructions.records import load
from qeclang.decoding import CSSBPBranchDecoder

code = load("examples/constructions/cyclic_126_30_10.json").lower()
prior = 2 * 0.05 / 3
decoder = CSSBPBranchDecoder(code, prior, prior, max_iterations=30,
                             max_weight=6, max_nodes=1000)
decision = decoder.decode(0x12047144800a0ae8, 0x1018d001004000)
assert decision.x.search is None
assert decision.z.baseline.error.bit_count() == 24
assert decision.z.replaced and decision.z.search.weight == 6
```

`BPBranchDecoder` is the binary component. The CSS adapter gives each
component separate limits. Both preserve converged decisions and skip
contradictory equations or priors. After BP stalls, the default first
computes an OSD0 baseline. The branch search respects all deterministic
prior bits. A valid baseline is replaced only on a strict weight
improvement. A tie, radius exclusion or node cutoff keeps the original
decision. If OSD0 is disabled (`fallback="none"`) or its augmented matrix
exceeds `max_osd_bits`, a successful branch search can still supply the
correction. Inspect `baseline` and `search` to distinguish these paths.

Lower Hamming weight need not increase likelihood with nonuniform priors
or improve logical recovery. For example, take four sites, no X checks
and Z check masks 13 and 14. X errors 3 and 4 have identical syndromes
and differ by a nontrivial logical. Changing a correction from 3 to 4
helps one of these errors and harms the other. The six-flip example was
selected from a known failure. The [held-out comparison](../experiments/order_63/branch_results.md)
measures gains and losses on new errors.
