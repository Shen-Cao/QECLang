# Lean replay of half-support exclusions

[Documentation](../../README.md) / [Workflows](../README.md) / [Lean verification](README.md)

The abstract theorem `half_support_criterion` applies at every finite width.
Choose radii `a ≤ b` and one representative of weight at most `a` for each
syndrome attained at that radius. Exclusion through `a+b` is equivalent to
membership in the same-sector stabilizer span for every required difference
between a support of weight at most `b` and its representative. The proof
splits a physical vector into two parts and uses closure of the span under
XOR. The module also proves the even and odd threshold cases. A separate
nontrivial upper witness is needed to conclude a finite distance.
[Theorem](../../../formal/QECLang/HalfSupport.lean).

The executable checker offers a second route on small instances. It evaluates
the submitted generator-index lists as literal XORs and adds zero to the
resulting pool. For each physical vector of weight at most the threshold
and zero opposite-sector syndrome, it checks that the vector is in the pool
or is the XOR of two pool entries. This works for v3 certificates because
the two half-supports of a cycle have the same syndrome, so their differences
with a common representative sum to that cycle. Lean proves that the vector
enumeration is complete and that accepting the coverage check entails
stabilizer membership for every such vector.
[Checker](../../../formal/QECLang/ExclusionChecker.lean).

## Reproduce a certificate

From the repository root with QECLang installed and its pinned Lean toolchain
available, the following checks the X sector of a five-site repetition code.
Its only nonzero zero-syndrome X support occupies all five sites.

```sh
mkdir -p output/lean-exclusion
python - <<'PY'
from pathlib import Path
import json
from qeclang.algebra import BinaryMatrix
from qeclang.analysis.low_weight import certify_low_weight
from qeclang.codes import CSSCode
from qeclang.io import dump

folder = Path("output/lean-exclusion")
code = CSSCode(BinaryMatrix((), 5), BinaryMatrix((3, 6, 12, 24), 5))
dump(code, folder / "code.json")
record = certify_low_weight(code, "x", through=4)
(folder / "proof.json").write_text(json.dumps(record))
PY
python scripts/verify_lean_exclusion.py output/lean-exclusion/code.json output/lean-exclusion/proof.json
```

Successful compilation returns `lean_literal_verified` with the source and
record identifiers, sector, and excluded threshold. Add `--emit-source` to
inspect the generated Lean file. The test suite also replays an example with
nonempty stabilizer coefficients. Removing those coefficients or raising the
repetition-code threshold to five makes the corresponding Lean check fail.

## Bounds and trust

The Python exporter admits completed v3 records, checks their native source
binding and coverage, then translates the physical rows, threshold, and
coefficient indices into Lean literals. Lean's conclusion applies to **those
literals**. JSON decoding, presentation fingerprints and faithful translation
are on the Python side of the boundary. The independent reader for the
large sparse-branch campaign remains a Python implementation.

The executable Lean checker scans all `2^n` physical vectors and can test
quadratically many pairs of pool entries per vector. The exporter defaults to
eight qubits and additionally caps work, input size, generated source size,
coefficient indices and compiler time. Run `python scripts/check_formal.py`
to build the library, run its fixtures and audit theorem dependencies.
