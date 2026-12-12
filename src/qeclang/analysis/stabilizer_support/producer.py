"""Gray traversal of stabilizer spaces and minimum-support intersection invariants."""
from collections import Counter

from qeclang.algebra.polynomial import WorkLimitExceeded
from ..certificate_io import presentation_fingerprint
from .model import SupportLimits, admit, basis_work, charge, conclusion, result, summary_work


def _bases(code, method, limits, used):
    charge(limits, used, "steps", basis_work(code))
    if method == "css":
        return tuple(matrix.row_basis().rows for matrix in (code.hx, code.hz))
    n = code.n
    return (tuple(g.x | (g.z << n) for g in code.basis),)


def _minima(code, bases, limits, used):
    counts = {}
    weight, overflow = code.n + 1, False
    css = len(bases) == 2
    mask = (1 << code.n) - 1 if not css and bases[0] else 0
    required = 0
    for rows in bases:
        rank = len(rows)
        if rank >= (limits.max_words - used["words"] - required + 1).bit_length():
            raise WorkLimitExceeded("nonidentity span exceeds max_words")
        required += (1 << rank) - 1
    charge(limits, used, "words", required)
    for rows in bases:
        size = (1 << len(rows)) - 1
        word = 0
        for i in range(1, size + 1):
            word ^= rows[(i & -i).bit_length()-1]
            support = word if css else (word & mask) | (word >> code.n)
            w = support.bit_count()
            if w > weight:
                continue
            if w < weight:
                counts.clear()
                weight, overflow = w, False
            if support in counts:
                # In CSS the second occurrence is the opposite pure word.
                # Their product has the same support and contributes a third.
                counts[support] += 2 if css else 1
            elif len(counts) < limits.max_supports:
                counts[support] = 1
            else:
                overflow = True
    if overflow:
        raise WorkLimitExceeded("minimum support set exceeds max_supports")
    return weight if counts else None, counts


def _profile(code, limits, used):
    method = admit(code, limits)
    bases = _bases(code, method, limits, used)
    weight, counts = _minima(code, bases, limits, used)
    m = len(counts)
    charge(limits, used, "steps", summary_work(m))
    charge(limits, used, "pairs", m*(m-1)//2 + sum(count > 1 for count in counts.values()))
    histogram = Counter()
    masks = sorted(counts)
    for i, mask in enumerate(masks):
        count = counts[mask]
        if count > 1:
            histogram[weight] += count*(count-1)//2
        for j in range(i):
            previous = masks[j]
            histogram[(mask & previous).bit_count()] += count * counts[previous]
    return dict(source=presentation_fingerprint(code), method=method, n=code.n,
                k=code.n-sum(map(len, bases)), minimum_weight=weight, multiplicity=sum(counts.values()),
                supports=[[hex(mask), counts[mask]] for mask in masks],
                intersections=[[value, histogram[value]] for value in sorted(histogram)])


def certify_support_profile(code, *, limits=SupportLimits()):
    """Count minimum nonidentity stabilizer supports, distinct from logical distance."""
    out = result(limits)
    try:
        profile = _profile(code, limits, out["usage"])
        out.update(status="certified", **profile)
    except WorkLimitExceeded as exc:
        out.update(status="budget_exhausted", reason=str(exc))
    return out


def certify_support_comparison(left, right, *, limits=SupportLimits()):
    """Look for a local-unitary obstruction under one shared traversal budget."""
    out = result(limits, compare=True)
    try:
        first = _profile(left, limits, out["usage"])
        second = _profile(right, limits, out["usage"])
        status, reason = conclusion(first, second)
        out.update(status=status, reason=reason, left=first, right=second)
    except WorkLimitExceeded as exc:
        out.update(status="budget_exhausted", reason=str(exc))
    return out
