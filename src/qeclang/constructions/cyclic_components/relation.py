"""Component indexing of original qubits and raw X/Z check rows."""

from dataclasses import InitVar, dataclass, field

from qeclang.algebra.polynomial import WorkLimitExceeded
from qeclang.constructions import LiftedProduct
from qeclang.symbolic import GroupAlgebraElement, GroupAlgebraMatrix
from .model import SCHEMA

_ADMITTED = object()


def child_lift(order, a, b):
    def matrix(exponents):
        element = GroupAlgebraElement.from_terms((order,), ((i,) for i in exponents))
        return GroupAlgebraMatrix(((element,),), 1, (order,))

    return LiftedProduct(matrix(a), matrix(b))


def _index(value, maximum, name):
    if type(value) is not int or not 0 <= value < maximum:
        raise ValueError(f"{name} must be an in-range integer")


@dataclass(frozen=True, slots=True)
class ComponentRelation:
    _admission: InitVar[object]
    source: str
    child_fingerprint: str
    parent_order: int
    child_order: int
    copies: int
    origin_a: int
    origin_b: int
    a_support: tuple[int, ...]
    b_support: tuple[int, ...]
    _max_indices: int = field(repr=False)

    def __post_init__(self, _admission):
        if _admission is not _ADMITTED:
            raise TypeError("construct a component relation by checking its certificate")

    @property
    def child(self):
        """A fresh normalized symbolic lift, with no allocation proportional to its order."""
        return child_lift(self.child_order, self.a_support, self.b_support)

    def certificate(self):
        return {
            "schema": SCHEMA,
            "source": self.source,
            "child": self.child_fingerprint,
            "parent_order": self.parent_order,
            "child_order": self.child_order,
            "copies": self.copies,
            "origin_a": self.origin_a,
            "origin_b": self.origin_b,
            "a_support": list(self.a_support),
            "b_support": list(self.b_support),
        }

    def _blocks(self, kind):
        if kind == "qubit":
            return self.origin_a, -self.origin_b
        if kind == "x_check":
            return (0,)
        if kind == "z_check":
            return (self.origin_a - self.origin_b,)
        raise ValueError("kind must be qubit, x_check or z_check")

    def embed_label(self, component, label, *, kind="qubit"):
        """Map one local data site or raw check row into the selected copy."""
        offsets = self._blocks(kind)
        _index(component, self.copies, "component")
        _index(label, len(offsets) * self.child_order, "child label")
        block, i = divmod(label, self.child_order)
        return (
            block * self.parent_order
            + (component + offsets[block] + self.copies * i) % self.parent_order
        )

    def project_label(self, label, *, kind="qubit"):
        """Return the copy and local label of one original data site or raw check row."""
        offsets = self._blocks(kind)
        _index(label, len(offsets) * self.parent_order, "parent label")
        block, i = divmod(label, self.parent_order)
        local, component = divmod((i - offsets[block]) % self.parent_order, self.copies)
        return component, block * self.child_order + local

    def _labels(self, labels, maximum):
        if type(labels) not in (tuple, list):
            raise ValueError("expected a sorted list or tuple of labels")
        limit = self._max_indices if maximum is None else maximum
        if type(limit) is not int or not 0 <= limit < 2**63:
            raise ValueError("max_indices must be a nonnegative bounded integer")
        count = len(labels)
        if count > limit:
            raise WorkLimitExceeded("label map exceeds max_indices")
        if type(labels) is tuple:
            return labels
        snapshot = tuple(labels[:count])
        if len(snapshot) != count or len(labels) != count:
            raise ValueError("label support changed during admission")
        return snapshot

    def embed(self, component, labels, *, kind="qubit", max_indices=None):
        """Embed a canonical support in linear time, yielding sorted original labels."""
        offsets = self._blocks(kind)
        _index(component, self.copies, "component")
        labels = self._labels(labels, max_indices)
        starts = [(component + offset) % self.parent_order for offset in offsets]
        # Each increasing block sequence wraps at most once modulo the parent
        # order. Joining its two ordered runs avoids a comparison sort.
        runs = [([], []) for _ in offsets]
        previous = -1
        for label in labels:
            _index(label, len(offsets) * self.child_order, "child label")
            if label <= previous:
                raise ValueError("child support must be sorted and distinct")
            previous = label
            block, i = divmod(label, self.child_order)
            position = starts[block] + self.copies * i
            wrap, within = divmod(position, self.parent_order)
            runs[block][1 - wrap].append(block * self.parent_order + within)
        return [site for pair in runs for segment in pair for site in segment]

    def project(self, labels, *, kind="qubit", max_indices=None):
        """Project sorted original labels to (component, child label) in input order."""
        self._blocks(kind)
        labels = self._labels(labels, max_indices)
        result, previous = [], -1
        for label in labels:
            mapped = self.project_label(label, kind=kind)
            if label <= previous:
                raise ValueError("parent support must be sorted and distinct")
            previous = label
            result.append(mapped)
        return result
