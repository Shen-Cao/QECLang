"""Generate closed minimum-weight theorems for full binary syndrome systems."""
from dataclasses import dataclass, fields
import subprocess

from qeclang.decoding.minimum_certificate import MinimumLimitExceeded
from qeclang.decoding.redundant.certificate import SCHEMA as REDUNDANT_SCHEMA, check_redundant_minimum, expand_checks
from .coverage import _bits
from .lean import check_literal_source


@dataclass(frozen=True)
class MinimumReplayLimits:
    max_axis: int = 128
    max_bits: int = 500_000
    max_work: int = 4_000_000
    max_source_bytes: int = 512_000
    timeout_seconds: int = 120
    max_indices: int = 16_384

    def __post_init__(self):
        for field in fields(self):
            value = getattr(self, field.name)
            if type(value) is not int or value < 0:
                raise ValueError(f"{field.name} must be a nonnegative integer")
        if not self.timeout_seconds:
            raise ValueError("timeout_seconds must be positive")


def _rows(rows, prices, n):
    return ",\n  ".join(f"({_bits(row, n)}, {price})"
                        for row, price in zip(rows, prices, strict=True))


def _boolean_list(syndrome, m):
    return "[" + ", ".join("true" if (syndrome >> i) & 1 else "false" for i in range(m)) + "]"


def _indices(values):
    return "[" + ", ".join(map(str, values)) + "]"


def render_minimum_literal(checks, syndrome, record, *, limits=MinimumReplayLimits()):
    """Emit all check rows in their original order, including zero-price rows."""
    if not isinstance(limits, MinimumReplayLimits):
        raise TypeError("expected MinimumReplayLimits")
    policy = dict(max_axis=limits.max_axis, max_bits=limits.max_bits, max_indices=limits.max_indices)
    check_redundant_minimum(checks, syndrome, record, **policy)
    combos = record.get("combinations", [])
    proof = record["proof"] if combos else record
    extra_work = sum(map(len, combos))
    m, n = checks.nrows + len(combos), checks.ncols
    indices = proof["parity_rows"]
    count = len(indices) if indices is not None else 0
    work = (n+1)*(m+1)*(n+3) + (count+extra_work)*(m+n+1)
    if work > limits.max_work:
        raise MinimumLimitExceeded("minimum literal exceeds max_work")
    if (20*n+64)*(m+1) + 32*(count+extra_work) + 2048 > limits.max_source_bytes:
        raise MinimumLimitExceeded("minimum literals exceed max_source_bytes")
    original = _rows(checks.rows, proof["prices"][:checks.nrows], n)
    target = _boolean_list(syndrome, checks.nrows)
    parity = "none" if indices is None else "some " + _indices(indices)
    word, weight = int(proof["correction"], 16), proof["weight"]
    module = "RedundantMinimum" if combos else "MinimumCorrection"
    extra = ""
    theorem = "checkMinimum"
    premises = "rows target"
    if combos:
        expanded, extended_target = expand_checks(checks, syndrome, combos, **policy)
        added = _rows(expanded.rows[checks.nrows:], proof["prices"][checks.nrows:], n)
        encoded = "[" + ", ".join(map(_indices, combos)) + "]"
        extra = (f"def combinations : List (List Nat) := {encoded}\n"
                 f"def priced : Demands {n} := rows ++ [{added}]\n"
                 f"def extendedTarget : List Bool := {_boolean_list(extended_target, m)}\n")
        theorem = "checkRedundant"
        premises = "(checks rows) combinations priced target extendedTarget"
    source = f"""import QECLang.{module}
set_option maxRecDepth 32768
set_option maxHeartbeats 32000000
namespace QECLangMinimum
open QECLang QECLang.Coverage QECLang.Minimum
def rows : Demands {n} := [{original}]
def target : List Bool := {target}
{extra}def candidate : Bits {n} := {_bits(word, n)}
def cap : Nat := {proof['capacity']}
def parityRows : Option (List Nat) := {parity}
theorem accepted : {theorem} {premises} candidate cap parityRows = true := by decide +kernel
theorem optimal : IsMinimum (checks rows) target candidate := {theorem}_sound accepted
theorem measured : weight candidate = {weight} := by decide +kernel
theorem minimum (other : Bits {n}) (same : syndrome (checks rows) other = target) :
    {weight} ≤ weight other :=
  Nat.le_trans (Nat.le_of_eq measured.symm) (optimal.2 other same)
end QECLangMinimum
"""
    if len(source.encode("utf-8")) > limits.max_source_bytes:
        raise MinimumLimitExceeded("generated minimum source exceeds max_source_bytes")
    return source


def verify_minimum_literal(checks, syndrome, record, *, project, limits=MinimumReplayLimits(),
                           runner=subprocess.run):
    """Verify the exact target syndrome, candidate weight and global lower bound."""
    text = render_minimum_literal(checks, syndrome, record, limits=limits)
    check_literal_source(text, project=project, filename="Minimum.lean",
                         timeout=limits.timeout_seconds, runner=runner)
    proof = record["proof"] if record["schema"] == REDUNDANT_SCHEMA else record
    return {"status": "lean_literal_verified", "source": record["source"],
            "predicate": "binary_minimum_correction", "minimum_weight": proof["weight"],
            "correction": proof["correction"], "syndrome": hex(syndrome),
            "width": checks.ncols, "checks": checks.nrows, "source_bytes": len(text.encode("utf-8"))}
