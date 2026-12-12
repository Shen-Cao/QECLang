"""Independent exhaustive transfer over physical simplex words and CC edges."""
from bisect import bisect_left

from qeclang.constructions.simplex import simplex_check


def _admit(m, length, max_words, max_transitions):
    if type(m) is not int or m < 2:
        raise ValueError("expected integer m at least two")
    if length is not None and (type(length) is not int or length < 2):
        raise ValueError("expected an open chain of length at least two")
    for name, cap in (("max_words", max_words), ("max_transitions", max_transitions)):
        if type(cap) is not int or not 0 <= cap < 2**63:
            raise ValueError(f"{name} must be a bounded nonnegative integer")
    # 2**(2**m-1) <= max_words iff 2**m <= bit_length(max_words).
    if m >= max_words.bit_length().bit_length():
        raise ValueError("simplex seed enumeration exceeds max_words")
    n = (1 << m)-1
    b = 1 << (m-1) if length is None else length
    states = 1 << (n-m)
    if b > 2 + (max_transitions-2*states) // states**2:
        raise ValueError("CC edge enumeration exceeds max_transitions")
    return n, b, states, 2*states + (b-2)*states**2


def _slices(syndrome, rows, b):
    """Read one syndrome layer using a cursor for each seed row."""
    pointers = [bisect_left(syndrome, i*b) for i in range(rows)]
    for j in range(b):
        mask = 0
        for i, position in enumerate(pointers):
            if position < len(syndrome) and syndrome[position] == i*b+j:
                mask |= 1 << i
                pointers[i] += 1
        yield mask


def _seed_table(m, n, states):
    checks = simplex_check(m)
    weights = [n+1]*states
    labels = [[] for _ in range(states)]
    for word in range(1 << n):
        target = checks.matvec(word)
        cost = word.bit_count()
        if cost > weights[target]:
            continue
        if cost < weights[target]:
            weights[target] = cost
            labels[target].clear()
        label = sum(((word >> ((1 << i)-1)) & 1) << i for i in range(m))
        labels[target].append(label)
    if any(not group or len(set(group)) != len(group) for group in labels):
        raise ArithmeticError("missing syndrome or ambiguous seed labels")
    return weights, labels


def _advance(previous, table, target, outputs):
    costs, counts, labels = previous
    weights, choices = table
    new_costs, new_counts, new_labels = [], [], []
    for edge in range(outputs):
        wanted = target ^ edge
        best = None
        winners = []
        for prior, prefix in enumerate(costs):
            cost = prefix + weights[wanted ^ prior]
            if best is None or cost < best:
                best = cost
                winners = [prior]
            elif cost == best:
                winners.append(prior)
        # Different paths are distinct physical corrections. They can end
        # in the same logical class, so only the XOR labels are deduplicated.
        total, union = 0, set()
        for prior in winners:
            local = choices[wanted ^ prior]
            total += counts[prior] * len(local)
            union.update(a ^ c for a in labels[prior] for c in local)
        new_costs.append(best + edge.bit_count())
        new_counts.append(total)
        new_labels.append(union)
    return new_costs, new_counts, new_labels


def transition_oracle(m, syndrome, length=None, *, max_words=1_000_000, max_transitions=50_000_000):
    """Count all lightest Z corrections without a Walsh transform or pruning.

    Visit each physical seed word once and every admissible pair of CC
    masks once per slice. Both end masks are zero. The work limits count
    words and transitions, excluding label-set operations and integer sizes.
    """
    n, b, states, transitions = _admit(m, length, max_words, max_transitions)
    if type(syndrome) not in (list, tuple) or len(syndrome) > (n-m)*b:
        raise ValueError("expected a list or tuple of violated X-check indices")
    last = -1
    for i in syndrome:
        if type(i) is not int or not last < i < (n-m)*b:
            raise ValueError("X-check indices must be strictly increasing and in range")
        last = i
    table = _seed_table(m, n, states)
    layer = [0], [1], [{0}]
    for j, target in enumerate(_slices(syndrome, n-m, b)):
        layer = _advance(layer, table, target, states if j+1 < b else 1)
    costs, counts, labels = layer
    return dict(minimum_weight=costs[0], multiplicity=counts[0], logical_classes=len(labels[0]),
                optimal_labels=sorted(labels[0]), words=1 << n, transitions=transitions)
