"""Admission limits and data-only syntax for cyclic direct-sum certificates."""

from dataclasses import dataclass, fields

from qeclang.algebra.polynomial import WorkLimitExceeded

SCHEMA = "qeclang.cyclic_components.v1"
FIELDS = (
    "schema",
    "source",
    "parent_order",
    "child_order",
    "copies",
    "origin_a",
    "origin_b",
    "child",
    "a_support",
    "b_support",
)


@dataclass(frozen=True, slots=True)
class ComponentLimits:
    """Bounds on group labels, support counts, arithmetic groups and mapped indices.

    The integer ceiling includes the physical length 2L. Arithmetic charges
    support admission/sorting, differences, Euclidean remainder divisions,
    paired term checks, child construction and fingerprint bookkeeping. These
    are work proxies; byte encoding, integer bit cost and Python overhead vary.
    """

    max_integer_bits: int = 4096
    max_terms: int = 100_000
    max_steps: int = 1_000_000
    max_map_indices: int = 100_000

    def __post_init__(self):
        for f in fields(self):
            value = getattr(self, f.name)
            if type(value) is not int or not 0 <= value < 2**63:
                raise ValueError(f"{f.name} must be a nonnegative bounded integer")
        if self.max_integer_bits > 4096:
            raise ValueError("max_integer_bits must not exceed 4096")


class UnsupportedComponents(ValueError):
    """The supplied lift is outside the scalar single-cyclic construction grammar."""


def integer(value, bits, name):
    if type(value) is not int or value < 0:
        raise ValueError(f"{name} must be a nonnegative integer")
    if value.bit_length() > bits:
        raise WorkLimitExceeded(f"{name} exceeds max_integer_bits")


def validate_wire(record, limits, work=None):
    """Check a bounded wire snapshot and detach both supports from caller-owned lists."""
    if not isinstance(limits, ComponentLimits):
        raise TypeError("expected ComponentLimits")
    if (
        type(record) is not dict
        or len(record) != len(FIELDS)
        or not all(k in record for k in FIELDS)
    ):
        raise ValueError("invalid cyclic-component certificate fields or schema")
    record = {key: record.get(key) for key in FIELDS}
    if record["schema"] != SCHEMA:
        raise ValueError("invalid cyclic-component certificate fields or schema")
    for key in ("source", "child"):
        value = record[key]
        if (
            type(value) is not str
            or len(value) != 64
            or any(c not in "0123456789abcdef" for c in value)
        ):
            raise ValueError(f"invalid {key} construction fingerprint")
    for key in ("parent_order", "child_order", "copies", "origin_a", "origin_b"):
        integer(record[key], limits.max_integer_bits, key)
    L, T, copies = record["parent_order"], record["child_order"], record["copies"]
    if not 1 <= T <= L or not 1 <= copies <= L or max(record["origin_a"], record["origin_b"]) >= L:
        raise ValueError("invalid cyclic-component dimension or origin label")
    if L.bit_length() + 1 > limits.max_integer_bits:
        raise WorkLimitExceeded("parent physical length exceeds max_integer_bits")
    if divmod(L, T) != (copies, 0):
        raise ValueError("parent order must be the product of the child order and the copy count")
    supports = (record["a_support"], record["b_support"])
    if any(type(row) is not list for row in supports):
        raise ValueError("expected two child support arrays")
    lengths = tuple(map(len, supports))
    total = sum(lengths)
    if total > limits.max_terms:
        raise WorkLimitExceeded("child support arrays exceed max_terms")
    if work is not None:
        work.charge(1 + total)
    for key, origin, support, size in zip(
        ("a_support", "b_support"), (record["origin_a"], record["origin_b"]), supports, lengths
    ):
        row = tuple(support[:size])
        if len(row) != size or len(support) != size:
            raise ValueError("child support changed during admission")
        record[key] = row
        previous = -1
        for site in row:
            integer(site, limits.max_integer_bits, "child exponent")
            if not previous < site < T:
                raise ValueError("child exponents must be sorted, distinct and in range")
            previous = site
        if row and row[0] != 0:
            raise ValueError("normalized nonempty child support must begin at zero")
        if not row and origin != 0:
            raise ValueError("empty child support requires a zero origin")
    return record


def validate_component_certificate(record, *, limits=ComponentLimits()):
    """Validate wire shape, bounded dimensions, and canonical child supports."""
    validate_wire(record, limits)
