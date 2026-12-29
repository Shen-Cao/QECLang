# Binary row rank in Lean

[Documentation](../../README.md) / [Workflows](../README.md) / [Lean verification](README.md)

For arbitrary finite binary matrices of the following shapes,
[`QECLang.BinaryRank.rank_certificate`](../../../formal/QECLang/RankMatrix.lean)
proves that **A has row rank r over GF(2)** whenever
`A = UV`, `WU = Iᵣ` and `VZ = Iᵣ`. The theorem includes empty dimensions
and rank zero.

| Matrix | A | U | V | W | Z |
| --- | --- | --- | --- | --- | --- |
| Rows × columns | m × n | m × r | r × n | r × m | n × r |

## Why the three equations suffice

[Row rank](../../../formal/QECLang/RankSpan.lean) counts independent row
extensions. Starting with the zero vector, process the rows from last to
first. A row already in the span leaves it unchanged. Any other row doubles
the span by adding a disjoint XOR translate. Lean proves that this list
contains exactly the vectors in `QECLang.InSpan`, without duplicates, and
has length two raised to the row rank.

* **Upper bound.** Every row combination `xA = (xU)V` uses one of at most
  2ʳ coefficient vectors for V. Hence `rank A ≤ r`.
* **Lower bound.** Substituting `A = UV` and using both inverse equations
  gives `WAZ = (WU)(VZ) = Iᵣ`.
  Every r-bit vector y therefore equals `((yW)A)Z`. Multiplication by Z
  maps the row span of A onto all 2ʳ words, so `r ≤ rank A`.

## Check the supplied rows

The [checker](../../../formal/QECLang/RankChecker.lean) takes each matrix
as a declared width and an ordered list of Boolean rows.
`QECLang.BinaryRank.checkRaw m n r a u v w z` checks `r ≤ min m n`, all
five widths and row counts, every row length and the three products.
An explicit width still matters when the row list is empty.

If the check returns true, `checkRaw_sound` supplies the parsed matrices
and equations. `checkRaw_rank` concludes `rankOf m n a = some r` for the
parsed source alone. Evaluating the rank definition directly can enumerate
an exponential span. Checking the certificate avoids that enumeration.
A rejection can indicate a bad witness even when the claimed rank is correct.

Run `python scripts/check_formal.py` from the repository root to build the
proofs, run the fixtures and audit theorem dependencies. The
[rank fixtures](../../../formal/QECLang/RankFixtures.lean) include an empty
axis, redundant rows and a 3 × 4 matrix with packed rows `[0xe, 0x5, 0xb]`.
Its four row-space elements are `0x0`, `0x5`, `0xb` and `0xe`. The fixture
proves rank two by checking the certificate and applying soundness.

```lean
import QECLang.RankFixtures

open QECLang.BinaryRank QECLang.RankFixtures

example : rankOf 3 4 a = some 2 :=
  checkRaw_rank (show checkRaw 3 4 2 a u v w z = true by decide)
```

The negative fixtures break each inverse equation separately, reverse the
columns of A alone, supply malformed shapes or change the claimed rank
while keeping the original factors. The checker rejects each case.

## Source binding and limits

**Supply A independently.** The [v1 record](../../analysis/evidence.md#portable-records)
of kind `binary_rank` stores the claim, a source fingerprint and U, V, W, Z.
It omits A. Constructing A from UV loses the source check. For each packed
row, bit j is column j. Preserve row order and expand exactly `ncols` bits,
least significant bit first. For example, `0xe` at width four becomes
`[false, true, true, true]`.

Reversing the columns of A and V together and reversing the rows of Z
preserves the equations. Lean then proves the rank of the permuted source.
The [Python reader](../../../src/qeclang/analysis/certificate_io.py) checks
the record against the independently supplied matrix. Python certificate
production, JSON decoding, fingerprints and faithful translation to Lean
literals remain outside the proof.

The project uses Lean 4.28.0 without Mathlib or external Lake packages.
The [audit](../../../formal/Audit.lean) permits only `propext` as an axiom
dependency. The compiled fixture executable also relies on the compiler
and runtime. The theorem concerns binary row rank. It makes no claim about
column rank, another library's rank definition, polynomial traces, CSS
interpretation or end-to-end verification.

The checkout includes the theorem, small fixtures and audit. Local prototype
qualification used explicit row-subset enumeration for all 689 binary
matrices with both axes from zero through three and 19 additional controls.
Those 708 comparisons included 698 applications of the theorem to accepted
literals. The bulk data and generated replay are outside the distribution.
