"""Independent original-site branch metrics and backward tail-biting minimization."""
from dataclasses import dataclass

from qeclang.algebra.polynomial import WorkLimitExceeded
from ..physical import keys, require


@dataclass(frozen=True, slots=True)
class ReverseLayout:
    order: int
    origins: tuple[int, int]
    spans: tuple[int, int]
    delays: tuple
    reference: tuple[int, int]
    input_bits: int

    @property
    def memory(self):
        return max(self.spans)


def _block(shifts, order, budget):
    budget.charge(1+len(shifts))
    if not shifts:
        return 0, 0, ()
    taps = sorted(i % order for i in shifts)
    # Starting immediately after the omitted gap gives the shortest containing
    # forward arc. Include the gap through the original boundary explicitly.
    span, origin = min((order-(site-previous), site) for site, previous in
                       zip(taps, [taps[-1]-order, *taps[:-1]]))
    return origin, span, tuple((site-origin) % order for site in taps)


def checked_layout(item, declared, budget):
    left, right = (_block(shifts, item.chart.order, budget) for shifts in item.original_taps)
    orig = left[0], right[0]
    spans = left[1], right[1]
    free = item.entry.F.bit_length()-1
    require(keys(declared, ("offsets", "spans", "memory", "input_bits")), "invalid coset geometry")
    for key, expected in (("offsets", orig), ("spans", spans)):
        value = declared[key]
        require(type(value) is list and len(value) == 2 and
                all(type(v) is int and v == e for v, e in zip(value, expected)),
                "cyclic origins or spans differ from the original stabilizer rows")
    require(type(declared["memory"]) is int and declared["memory"] == max(spans) and
            type(declared["input_bits"]) is int and declared["input_bits"] == free,
            "trellis memory or canonical multiplier width mismatch")
    return ReverseLayout(item.chart.order, orig, spans, (left[2], right[2]), item.reference, free)


def _visits(usage, limits, count):
    if count > limits.max_state_visits-usage["state_visits"]:
        raise WorkLimitExceeded("backward metric initialization or scanning exceeds max_state_visits")
    usage["state_visits"] += count


def _transition(usage, limits):
    if usage["transitions"] >= limits.max_transitions:
        raise WorkLimitExceeded("backward predecessor evaluation exceeds max_transitions")
    usage["transitions"] += 1


def _start_cost(plan, start, states, delays, limits, usage):
    """Minimize suffix costs to this terminal history, then query the same initial history."""
    unreachable = 2*plan.order + 1
    _visits(usage, limits, states)
    suffix = [unreachable]*states
    suffix[start] = 0
    left, right = delays
    for time in reversed(range(plan.order)):
        _visits(usage, limits, states)
        prior = [unreachable]*states
        # Read original physical bit time+c in each block. No reference word
        # or candidate multiplier is rotated by the reader.
        lv = (plan.reference[0] >> ((time+plan.origins[0]) % plan.order)) & 1
        rv = (plan.reference[1] >> ((time+plan.origins[1]) % plan.order)) & 1
        for successor, after in enumerate(suffix):
            _visits(usage, limits, 1)
            if after == unreachable:
                continue
            if states == 1:
                # With no history both allowed inputs enter the same state.
                predecessors = ((0, 0), (0, 1)) if time < plan.input_bits else ((0, 0),)
            else:
                bit = successor & 1
                if time >= plan.input_bits and bit:
                    continue
                # Dropping the newest bit exposes the predecessor's known
                # low bits. Its oldest bit was discarded on the forward shift.
                base = successor >> 1
                predecessors = ((base, bit), (base+states//2, bit))
            for previous, bit in predecessors:
                _transition(usage, limits)
                window = previous*2 + bit
                weight = (lv ^ ((left & window).bit_count() & 1)) + (rv ^ ((right & window).bit_count() & 1))
                prior[previous] = min(prior[previous], after+weight)
        suffix = prior
    if suffix[start] == unreachable:
        raise ValueError("allowed initial history admits no closed path")
    return suffix[start]


def backward_minimum(plan, limits, usage):
    width = plan.memory
    if width > limits.max_span:
        raise WorkLimitExceeded("backward trellis exceeds max_span")
    if width >= limits.max_states.bit_length():
        raise WorkLimitExceeded("backward history count exceeds max_states")
    states = 1 << width
    if states > limits.max_metric_entries//2:
        raise WorkLimitExceeded("two backward metric rows exceed max_metric_entries")
    free_history = max(0, width-(plan.order-plan.input_bits))
    padding = width-free_history
    delays = tuple(sum(1 << delay for delay in positions) for positions in plan.delays)
    best = 2*plan.order+1
    for history in range(1 << free_history):
        cost = _start_cost(plan, history << padding, states, delays, limits, usage)
        best = min(best, cost)
        usage["starts_completed"] += 1
    return best
