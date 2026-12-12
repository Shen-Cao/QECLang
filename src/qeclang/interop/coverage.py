"""Bounded translation of checked binary coverage cuts into closed Lean theorems."""
from dataclasses import dataclass, fields
import subprocess

from qeclang.decoding.coverage_certificate import check_coverage_cut
from .lean import check_literal_source


@dataclass(frozen=True)
class CoverageReplayLimits:
    max_axis: int = 128
    max_bits: int = 500_000
    max_work: int = 1_000_000
    max_source_bytes: int = 256_000
    timeout_seconds: int = 90

    def __post_init__(self):
        for field in fields(self):
            value = getattr(self, field.name)
            if type(value) is not int or value < 0:
                raise ValueError(f"{field.name} must be a nonnegative integer")
        if not self.timeout_seconds:
            raise ValueError("timeout_seconds must be positive")


def _bits(word, n):
    return "".join("(Bits.cons true " if (word >> j) & 1 else "(Bits.cons false "
                   for j in range(n)) + "Bits.nil" + ")"*n


def render_coverage_literal(checks, syndrome, record, *, remaining, forbidden=0, child=None,
                            limits=CoverageReplayLimits()):
    """Show the exact charged rows, available sites and claimed exclusion.

    The theorem excludes every allowed small vector with odd parity on
    the positive-price rows. Extra syndrome equations only restrict the
    set of completions. Mapping these literals to a search is external.
    """
    if not isinstance(limits, CoverageReplayLimits):
        raise TypeError("expected CoverageReplayLimits")
    check_coverage_cut(checks, syndrome, record, remaining=remaining, forbidden=forbidden,
                       child=child, max_axis=limits.max_axis, max_bits=limits.max_bits)
    n = checks.ncols
    allowed = (1 << n) - 1 - forbidden
    priced = [(row, price) for row, price in zip(checks.rows, record["prices"], strict=True) if price]
    # Each eligible singleton and the candidate need at most one dot
    # product per charged row. Include building and traversing the site list.
    work = (n+1)*(len(priced)+1)*(allowed.bit_count()+2)
    if work > limits.max_work:
        raise ValueError("coverage literal exceeds max_work")
    if (len(priced)+2)*(20*n+64)+2048 > limits.max_source_bytes:
        raise ValueError("coverage literals exceed max_source_bytes")
    demands = ",\n  ".join(f"({_bits(row, n)}, {price})" for row, price in priced)
    statements = [
        "import QECLang.CoverageChecker",
        "set_option maxRecDepth 16384",
        "set_option maxHeartbeats 12000000",
        "namespace QECLangCut",
        "open QECLang QECLang.Coverage",
        f"def allowed : Bits {n} := {_bits(allowed, n)}",
        f"def rows : Demands {n} := [{demands}]",
        f"def budget : Nat := {remaining}",
        f"def cap : Nat := {record['capacity']}",
    ]
    if child is None:
        test = "checkCut rows allowed cap budget"
        extra, proof = "", "checkCut_sound checked e sub small"
    else:
        statements.append(f"def site : Bits {n} := {_bits(1 << child, n)}")
        test = "checkChild rows allowed site cap budget"
        extra = " (containsSite : SupportSubset site e)"
        proof = "checkChild_sound checked e sub small containsSite"
    statements.extend([
        f"theorem checked : {test} = true := by decide",
        f"theorem excluded (e : Bits {n}) (sub : SupportSubset e allowed)",
        f"    (small : weight e ≤ budget){extra} : ¬ Satisfies e rows :=",
        f"  {proof}", "end QECLangCut", "",
    ])
    result = "\n".join(statements)
    if len(result.encode("utf-8")) > limits.max_source_bytes:
        raise ValueError("generated coverage source exceeds max_source_bytes")
    return result


def verify_coverage_literal(checks, syndrome, record, *, project, remaining, forbidden=0, child=None,
                            limits=CoverageReplayLimits(), runner=subprocess.run):
    """Use the selected Lean project to verify the supplied local exclusion."""
    text = render_coverage_literal(checks, syndrome, record, remaining=remaining, forbidden=forbidden,
                                   child=child, limits=limits)
    check_literal_source(text, project=project, filename="Coverage.lean",
                         timeout=limits.timeout_seconds, runner=runner)
    return {"status": "lean_literal_verified", "source": record["source"],
            "predicate": "coverage_child" if child is not None else "coverage_node",
            "width": checks.ncols, "syndrome": hex(syndrome), "forbidden": hex(forbidden),
            "remaining": remaining, "child": child, "source_bytes": len(text.encode("utf-8"))}
