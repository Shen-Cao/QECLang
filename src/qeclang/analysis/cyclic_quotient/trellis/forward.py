"""Forward tail-biting dynamic programming over canonical boundary multipliers."""
from qeclang.algebra.polynomial import WorkLimitExceeded
from .geometry import state_count


class TrellisWork:
    def __init__(self, limits):
        self.limits = limits
        self.usage = dict(algebra_steps=0, transitions=0, state_visits=0, traceback_entries=0, starts_completed=0)

    def visits(self, count):
        if count > self.limits.max_state_visits - self.usage["state_visits"]:
            raise WorkLimitExceeded("trellis initialization, scanning or traceback exceeds max_state_visits")
        self.usage["state_visits"] += count

    def transition(self):
        if self.usage["transitions"] >= self.limits.max_transitions:
            raise WorkLimitExceeded("trellis branch evaluations exceed max_transitions")
        self.usage["transitions"] += 1


def _fixed_start(layout, states, start, work, trace=None):
    """Minimize L stages at fixed start and finish; optionally record optimal predecessor bits."""
    inf = 2*layout.order+1
    mask = states-1
    t0, t1 = layout.taps
    r0, r1 = layout.references
    work.visits(states)
    previous = [inf]*states
    previous[start] = 0
    for i in range(layout.order):
        work.visits(states)
        current = [inf]*states
        ref0, ref1 = (r0 >> i) & 1, (r1 >> i) & 1
        choices = (0, 1) if i < layout.input_bits else (0,)
        for state, prior in enumerate(previous):
            work.visits(1)
            if prior == inf:
                continue
            for bit in choices:
                work.transition()
                window = (state << 1) | bit
                successor = window & mask
                left = ref0 ^ ((window & t0).bit_count() & 1)
                right = ref1 ^ ((window & t1).bit_count() & 1)
                value = prior + left + right
                if value < current[successor]:
                    current[successor] = value
                    if trace is not None:
                        # At width zero both inputs are self-loops. Otherwise
                        # successor already stores the input as its low bit.
                        trace[i*states+successor] = state >> (layout.memory-1) if layout.memory else bit
        previous = current
    result = previous[start]
    if result == inf:
        raise ArithmeticError("an admitted initial history has no compatible closed path")
    return result


def _recover(layout, states, start, best, work):
    if layout.order > work.limits.max_traceback_entries//states:
        raise WorkLimitExceeded("winning-start traceback exceeds max_traceback_entries")
    entries = layout.order*states
    work.visits(entries)
    trace = bytearray(entries)
    work.usage["traceback_entries"] = entries
    if _fixed_start(layout, states, start, work, trace) != best:
        raise ArithmeticError("winning-start forward replay changed its optimum")
    multiplier, state = 0, start
    for i in reversed(range(layout.order)):
        work.visits(1)
        previous_bit = trace[i*states+state]
        if layout.memory:
            bit = state & 1
            state = (state >> 1) | (previous_bit << (layout.memory-1))
        else:
            bit = previous_bit
        if bit:
            multiplier |= 1 << i
    if state != start or multiplier.bit_length() > layout.input_bits:
        raise ArithmeticError("traceback failed to reconstruct a canonical closed multiplier")
    return multiplier


def solve(layout, baseline, limits, work):
    """Return an optimum and attaining multiplier, with at most one traceback rerun."""
    states = state_count(layout, limits)
    # The final deg(g) multiplier coefficients are zero in the canonical
    # representative modulo F; hence these newest initial history bits vanish.
    fixed = min(layout.memory, layout.order-layout.input_bits)
    best, winner = baseline, None
    for start in range(0, states, 1 << fixed):
        cost = _fixed_start(layout, states, start, work)
        work.usage["starts_completed"] += 1
        if start == 0 and cost > baseline:
            raise ArithmeticError("zero-history search lost the feasible canonical representative")
        if cost < best:
            best, winner = cost, start
    if winner is None:
        return baseline, 0
    return best, _recover(layout, states, winner, best, work)
