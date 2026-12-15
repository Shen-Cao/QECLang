# Checked local exclusions for syndrome decoding

[Documentation](../../README.md) / [Workflows](../README.md) / [Lean verification](README.md)

The [coverage decoder](../../decoding/branch.md#additional-coverage-bound)
can sometimes rule out a whole search node. Sometimes it can exclude
only completions using one proposed site. The Lean checker establishes
both statements for arbitrary finite binary widths from integer prices.

## Local claim

Let F be the mask of eligible sites, r the remaining flip allowance
and U the checks with residual syndrome one. A completion must have
support in F, weight at most r and odd parity on each check in U.
We may retain any subset of U. An impossibility on that subset suffices.

Assign the retained checks nonnegative prices totalling P. Suppose
the sum P(j) of prices incident on each eligible site j is at most B.
Then a completion requires the following inequalities.

* For a whole node, P ≤ rB.
* For a completion containing j, P ≤ (r − 1)B + P(j).

Only a strict violation rules out the corresponding support. A child
cut can leave the parent open. The checker accepts any valid price
assignment, independently of how it was found.

## Formal argument

1. [Eligible singletons](../../../formal/QECLang/CoverageSites.lean) enumerate
   each allowed site exactly once. A nonzero support contains a
   singleton, and removing that singleton preserves eligibility.
2. [Weighted parity](../../../formal/QECLang/Coverage.lean) defines the
   payment of a vector as the sum of prices of rows on which it has odd
   parity. Payment is subadditive under XOR. Repeated singleton removal
   yields the first bound. Removing the prescribed site first yields
   the second, with its actual payment.
3. [Column checking](../../../formal/QECLang/CoverageColumns.lean) computes
   the load on the leading site, checks it if eligible and recurses
   on the remaining columns. The soundness theorem recovers the
   singleton hypothesis for every allowed site.
4. [The executable checker](../../../formal/QECLang/CoverageChecker.lean)
   combines the capacity scan and the strict inequality.
   `QECLang.Coverage.checkCut_sound` excludes every eligible small vector
   satisfying the priced demands. `checkChild_sound` additionally
   requires the proposed singleton to be contained in that vector.

The [kernel dependency audit](../../../formal/Audit.lean) allows only
propositional extensionality (`propext`). The concrete proofs use
`by decide` on typed literals. The [fixtures](../../../formal/QECLang/CoverageFixtures.lean)
include equality, excess column load, a feasible child, a forbidden
site and a proposed child of the wrong weight.

## Two actual search states

The [126-site example](../../experiments/order_63/coverage_decoding.md#a-changed-recovery)
uses Hz and initial syndrome `0x2b221c3f04cc08e1`. The
[reconstruction](../../../scripts/coverage_proof/examples.py) follows the
actual search through radius nine, including the exclusions inherited
from earlier siblings. Both examples retain 12 violated checks and
four remaining moves. Both use B = 60.

| Visit | Selected sites in branch order | Residual syndrome | Verified inequality |
|---:|---|---|---|
| 17 | 63, 125, 5, 52, 29 | `0x810381000c84880` | P = 270 > 4 × 60 |
| 589 | 69, 59, 9, 56, 125 | `0x40000ca8048c0880` | P = 210 > 3 × 60 + 15 for site 68 |

At visit 589 the node test alone fails because 210 ≤ 240. Site 68
would pay just 15, leaving 195 for at most three further sites.

Run from the repository root with the pinned Lean toolchain available.
Use the platform path separator between `src` and `scripts`.

```sh
mkdir -p output
export PYTHONPATH=src:scripts
python scripts/check_formal.py
python -m coverage_proof small
python -m coverage_proof node
python -m coverage_proof child --emit-certificate > output/child.json
python -m coverage_proof child --certificate output/child.json
python -m coverage_proof child --certificate output/child.json --emit-source > output/Cut.lean
```

Require `lean_literal_verified` from each verification. The emit
commands only prepare inputs. The [Python checker](../../../src/qeclang/decoding/coverage_certificate.py)
binds a price record to the original matrix fingerprint, syndrome,
forbidden mask, remaining allowance and optional child. It verifies
every column load and the strict inequality. Python tests compare the
criterion against 309,232 small queries including fixed masks and
eligible children. All 28,270 issued exclusions passed the explicit
completion oracle.

At `3827505` the following elapsed times included the checked Python
translation, incremental Lean project build and compilation of the
generated file. The price-record sizes include the final newline.
The timing excludes reconstructing the example search state.

| Case | Price record bytes | Lean source bytes | Elapsed seconds |
|---|---:|---:|---:|
| Five-site control | 225 | 1,424 | 0.60 |
| Visit 17 | 383 | 29,952 | 1.86 |
| Visit 589 | 382 | 32,315 | 4.09 |

## Trusted boundary

The [exporter](../../../src/qeclang/interop/coverage.py) checks the numerical
record before emitting Boolean and natural-number literals. Default
limits bound each axis at 128, native payload at 500,000 bits, estimated
work at 1,000,000 units, emitted source at 256,000 bytes and each
compiler command at 90 seconds. The work proxy is (width + 1) ×
(charged rows + 1) × (eligible sites + 2). It is a size guard,
independent of the Lean heartbeat budget.

The kernel theorem concerns the emitted rows, prices, allowed mask,
radius and optional child. Matching those literals to a particular
search visit relies on the Python translation and reconstruction.
The result certifies a local exclusion. It does not prove complete
search-tree traversal, global minimality of the decoder output,
logical recovery or a distance theorem for the code.
