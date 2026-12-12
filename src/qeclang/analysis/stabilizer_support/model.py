"""Finite supports of minimum-weight stabilizer elements, including multiplicities."""
from dataclasses import asdict, dataclass, fields

from qeclang.algebra.polynomial import WorkLimitExceeded
from qeclang.codes import CSSCode, StabilizerCode


PROFILE = "qeclang.stabilizer_support.v1"
COMPARISON = "qeclang.stabilizer_support_comparison.v1"
SCOPE = "single_qubit_unitaries_and_site_permutations"
ATTRIBUTES = ("source", "method", "n", "k", "minimum_weight", "multiplicity",
              "supports", "intersections")


@dataclass(frozen=True, slots=True)
class SupportLimits:
    """Cumulative word and overlap visits with per-presentation shape limits."""
    max_axis: int = 1024
    max_matrix_bits: int = 8_000_000
    max_steps: int = 1_000_000
    max_words: int = 10_000_000
    max_supports: int = 4096
    max_pairs: int = 1_000_000
    max_table_entries: int = 16_384

    def __post_init__(self):
        for field in fields(self):
            value = getattr(self, field.name)
            if type(value) is not int or not 0 <= value < 2**63:
                raise ValueError(f"{field.name} must be a nonnegative bounded integer")


def usage():
    return dict(steps=0, words=0, pairs=0, peak_table_entries=0)


def charge(limits, usage, resource, count=1):
    if not 0 <= count <= getattr(limits, "max_" + resource) - usage[resource]:
        raise WorkLimitExceeded(f"support analysis exceeds max_{resource}")
    usage[resource] += count


def basis_work(code):
    """Precharge a deterministic elimination proxy even for a cached row basis."""
    if isinstance(code, CSSCode):
        return 1 + sum(m.ncols*(m.nrows+1) + m.nrows*min(m.shape) for m in (code.hx, code.hz))
    return 1 + 2*code.n*len(code.generators)


def summary_work(size):
    return 1 + size*(1 + size.bit_length())


def admit(code, limits):
    if isinstance(code, CSSCode):
        mx, mz = code.hx.nrows, code.hz.nrows
        axes = code.n, mx, mz
        method = "css"
    elif isinstance(code, StabilizerCode):
        mx = mz = len(code.generators)
        axes = code.n, mx
        method = "symplectic"
    else:
        raise TypeError("expected a binary CSS or signed stabilizer code")
    if max(axes) > limits.max_axis:
        raise WorkLimitExceeded("code dimensions exceed max_axis")
    if (mx + mz)*code.n + mx*mz > limits.max_matrix_bits:
        raise WorkLimitExceeded("code input and validation exceed max_matrix_bits")
    return method


def result(limits, *, compare=False, inspect=False):
    if not isinstance(limits, SupportLimits):
        raise TypeError("expected SupportLimits")
    schema = COMPARISON if compare else PROFILE
    row = dict(schema=schema.replace(".v1", "_inspection.v1") if inspect else schema,
               scope=SCOPE, status="invalid_record", reason=None, usage=usage(), limits=asdict(limits))
    if inspect:
        row.update(result_status=None, criterion=None)
    row.update(dict.fromkeys(("left", "right") if compare else ATTRIBUTES))
    return row


def conclusion(left, right):
    """Only a difference supplies a proof. Compare support multiplicities up to site relabeling."""
    for key in ("n", "k", "minimum_weight", "multiplicity"):
        if left[key] != right[key]:
            return "inequivalent", key
    if sorted(v for _, v in left["supports"]) != sorted(v for _, v in right["supports"]):
        return "inequivalent", "support_multiplicities"
    if left["intersections"] != right["intersections"]:
        return "inequivalent", "intersection_histogram"
    return "unresolved", "matching_invariants"
