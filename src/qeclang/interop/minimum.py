"""Generate closed minimum-weight theorems for full binary syndrome systems."""
from dataclasses import dataclass, fields
import subprocess

from qeclang.decoding.minimum_certificate import MinimumLimitExceeded, check_minimum_correction
from .coverage import _bits
from .lean import check_literal_source


@dataclass(frozen=True)
class MinimumReplayLimits:
    max_axis: int = 128
    max_bits: int = 500_000
    max_work: int = 4_000_000
    max_source_bytes: int = 512_000
    timeout_seconds: int = 120

    def __post_init__(self):
        for field in fields(self):
            value = getattr(self, field.name)
            if type(value) is not int or value < 0:
                raise ValueError(f"{field.name} must be a nonnegative integer")
        if not self.timeout_seconds:
            raise ValueError("timeout_seconds must be positive")


def render_minimum_literal(checks, syndrome, record, *, limits=MinimumReplayLimits()):
    """Emit all check rows in their original order, including zero-price rows."""
    if not isinstance(limits, MinimumReplayLimits):
        raise TypeError("expected MinimumReplayLimits")
    check_minimum_correction(checks, syndrome, record, max_axis=limits.max_axis, max_bits=limits.max_bits)
    m, n = checks.shape
    indices = record["parity_rows"]
    count = len(indices) if indices is not None else 0
    work = (n+1)*(m+1)*(n+3) + count*(m+n+1)
    if work > limits.max_work:
        raise MinimumLimitExceeded("minimum literal exceeds max_work")
    if (20*n+64)*(m+1) + 32*count + 2048 > limits.max_source_bytes:
        raise MinimumLimitExceeded("minimum literals exceed max_source_bytes")
    rows = ",\n  ".join(f"({_bits(row, n)}, {price})"
                        for row, price in zip(checks.rows, record["prices"], strict=True))
    target = ", ".join("true" if (syndrome >> i) & 1 else "false" for i in range(m))
    parity = "none" if indices is None else "some [" + ", ".join(map(str, indices)) + "]"
    word, weight = int(record["correction"], 16), record["weight"]
    source = f"""import QECLang.MinimumCorrection
set_option maxRecDepth 32768
set_option maxHeartbeats 32000000
namespace QECLangMinimum
open QECLang QECLang.Coverage QECLang.Minimum
def rows : Demands {n} := [{rows}]
def target : List Bool := [{target}]
def candidate : Bits {n} := {_bits(word, n)}
def cap : Nat := {record['capacity']}
def parityRows : Option (List Nat) := {parity}
theorem accepted : checkMinimum rows target candidate cap parityRows = true := by decide +kernel
theorem optimal : IsMinimum (checks rows) target candidate := checkMinimum_sound accepted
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
    return {"status": "lean_literal_verified", "source": record["source"],
            "predicate": "binary_minimum_correction", "minimum_weight": record["weight"],
            "correction": record["correction"], "syndrome": hex(syndrome),
            "width": checks.ncols, "checks": checks.nrows, "source_bytes": len(text.encode("utf-8"))}
