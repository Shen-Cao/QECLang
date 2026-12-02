"""Per-block cyclic origins for a fixed, original-coordinate stabilizer coset."""
from dataclasses import dataclass, field, replace

from qeclang.algebra.binary import set_bits
from qeclang.algebra.polynomial import WorkLimitExceeded
from ..chart import admit_chart
from ..logical import representative
from ..model import CyclicQuotientLimits
from ..words import decode_word

SCHEMA = "qeclang.cyclic_coset_minimum.v1"


@dataclass(frozen=True, slots=True)
class CosetTrellisLimits:
    """Separate cyclic chart, dense metric, transition and reconstruction quotas.

    Metric entries count two simultaneous state rows. Traceback uses one byte
    per admitted time/state entry on a rerun of the selected start. Python
    object overhead, coefficient widths and elapsed time are outside these counts.
    """
    quotient: CyclicQuotientLimits = field(default_factory=CyclicQuotientLimits)
    max_span: int = 16
    max_states: int = 65_536
    max_metric_entries: int = 131_072
    max_transitions: int = 10_000_000
    max_state_visits: int = 10_000_000
    max_traceback_entries: int = 1_000_000

    def __post_init__(self):
        if not isinstance(self.quotient, CyclicQuotientLimits):
            raise TypeError("expected cyclic quotient algebra limits")
        for name in ("max_span", "max_states", "max_metric_entries", "max_transitions",
                     "max_state_visits", "max_traceback_entries"):
            value = getattr(self, name)
            if type(value) is not int or not 0 <= value < 2**63:
                raise ValueError(f"{name} must be a nonnegative bounded integer")


@dataclass(frozen=True, slots=True)
class Layout:
    order: int
    offsets: tuple[int, int]
    spans: tuple[int, int]
    taps: tuple[int, int]
    references: tuple[int, int]
    input_bits: int

    @property
    def memory(self):
        return max(self.spans)

    def wire(self):
        return {"offsets": list(self.offsets), "spans": list(self.spans), "memory": self.memory,
                "input_bits": self.input_bits}

    def with_references(self, base, budget):
        """Reuse these two tap masks for another class of the same sector."""
        refs = []
        for word, shift in zip(base, self.offsets):
            budget.charge()
            refs.append(_rotate(word, shift, self.order))
        return replace(self, references=tuple(refs))


def admit_coset(lift, certificate, sector, coordinates, limits, budget):
    chart = admit_chart(lift, certificate, limits.quotient, budget)
    return admit_coordinates(chart, sector, coordinates, budget)


def admit_coordinates(chart, sector, coordinates, budget):
    """Construct a class representative on an already checked chart."""
    if sector not in ("x", "z") or type(coordinates) is not list or len(coordinates) != 2:
        raise ValueError("coset requires sector x or z and two quotient coordinates")
    entry = chart.sectors[sector]
    a, b = (decode_word(w, chart.order) for w in coordinates)
    if max(a.bit_length(), b.bit_length()) >= entry.g.bit_length():
        raise ValueError("coset coordinates must be reduced modulo the sector divisor")
    base = representative(entry, a, b, chart.modulus, budget)
    return chart, entry, (a,b), base


def _arc(word, order, budget):
    """Minimal containing circular interval; least origin resolves equal gaps."""
    budget.charge(1 + word.bit_count())
    if not word:
        return 0, 0
    sites = iter(set_bits(word))
    first = previous = next(sites)
    origin, gap = first, 0
    for site in sites:
        if site-previous > gap:
            origin, gap = site, site-previous
        previous = site
    if first+order-previous >= gap:
        origin, gap = first, first+order-previous
    return origin, order-gap


def _rotate(word, shift, order):
    if not shift:
        return word
    return (word >> shift) | ((word & ((1 << shift) - 1)) << (order-shift))


def plan_layout(entry, base, chart, budget):
    offsets, spans, taps, refs = [], [], [], []
    for generator, reference in zip((entry.t, entry.s), base):
        origin, span = _arc(generator, chart.order, budget)
        budget.charge()
        offsets.append(origin)
        spans.append(span)
        taps.append(_rotate(generator, origin, chart.order))
        refs.append(_rotate(reference, origin, chart.order))
    return Layout(chart.order, tuple(offsets), tuple(spans), tuple(taps), tuple(refs), entry.F.bit_length()-1)


def state_count(layout, limits):
    # Avoid constructing an integer of exponential magnitude before admission.
    if layout.memory > limits.max_span:
        raise WorkLimitExceeded("trellis window exceeds max_span")
    if layout.memory >= limits.max_states.bit_length():
        raise WorkLimitExceeded("trellis state count exceeds max_states")
    count = 1 << layout.memory
    if count > limits.max_metric_entries//2:
        raise WorkLimitExceeded("two trellis metric rows exceed max_metric_entries")
    return count
