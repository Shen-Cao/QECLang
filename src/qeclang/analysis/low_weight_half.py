"""Streaming half-support stars for general finite CSS weight exclusion.

The first support in each small syndrome bucket is the representative. Stars
within small buckets prove exclusion through twice the small radius. An odd
final layer adds stars from the next radius to the same representatives.
Supports are ordered by weight and then lexicographic increasing site tuples.
"""
from itertools import combinations

from qeclang.algebra.polynomial import WorkLimitExceeded

MEMBERSHIP_ROW_BITS = 16


class HalfWorkspace:
    """One shared payload cap for table, buffers, basis and retained proof.

The bit proxy excludes Python object overhead and includes exact packed keys,
representative masks, conservative current-word/iterator buffers and minimum
array delimiters. Reservations are monotone; nothing depends on garbage
collection freeing an earlier buffer. Callers reserve basis/proof additions
on this same object while a target generator is suspended.
    """

    def __init__(self, n, checks, through, limits, cost, *, reserved=0, reader=False):
        self.used = cost + reserved
        self.maximum = limits["max_bits"]
        self.bucket_bits = checks + n + MEMBERSHIP_ROW_BITS
        radius = (min(n, through) + 1) // 2
        width = max(1, n.bit_length())
        # Four support buffers, packed working words, and a reader combinations
        # pool or producer column keys. Empty physical spaces need no table.
        buffers = (4 * radius * width + 6 * n + 4 * checks
                   + (2 * n * width if reader else n * (checks + width))) if n else 0
        self.reserve(buffers)

    def reserve(self, bits):
        if bits > self.maximum - self.used:
            raise WorkLimitExceeded("half-support concurrent payload exceeds max_bits")
        self.used += bits


def capped_half_support_rows(n, through, cap, *, meter=None):
    """Return min(cap, sum(C(n,j), j=1..ceil(min(n,through)/2))).

This upper bound on nonzero star obligations never constructs a full large
binomial sum. The next binomial has at most cap*n before division; all native
callers first bound the physical axis. No subset enumeration occurs here.
    """
    if any(type(value) is not int or value < 0 for value in (n, through, cap)):
        raise ValueError("capped half-support row bounds require nonnegative integers")
    if not cap:
        return 0
    count, term = 0, 1
    for weight in range(1, (min(n, through) + 1) // 2 + 1):
        if meter is not None:
            meter.charge()
        term = term * (n - weight + 1) // weight
        if term >= cap - count:
            return cap
        count += term
    return count


def _producer_supports(n, weight, meter):
    """Advance a mutable lexicographic combination without a physical-site pool."""
    meter.charge(1 + weight)
    sites = list(range(weight))
    while True:
        meter.charge(1 + weight)
        yield tuple(sites)
        position = weight - 1
        while position >= 0:
            meter.charge()
            if sites[position] != n - weight + position:
                break
            position -= 1
        if position < 0:
            return
        meter.charge(weight - position)
        sites[position] += 1
        for offset in range(position + 1, weight):
            sites[offset] = sites[offset - 1] + 1


def _producer_signature(sites, keys, meter):
    meter.charge(1 + len(sites))
    syndrome, word = 0, 0
    for site in sites:
        syndrome ^= keys[site]
        word |= 1 << site
    return syndrome, word


def producer_targets_half(incidence, through, meter, workspace):
    """Yield packed stars; retain only exact small-bucket representatives."""
    n = len(incidence)
    if not n:
        return
    effective, representatives, keys = min(through, n), {}, []
    for column in incidence:
        meter.charge(1 + len(column))
        key = 0
        for check in column:
            key |= 1 << check
        keys.append(key)
    small = effective // 2
    for weight in range(small + 1):
        for sites in _producer_supports(n, weight, meter):
            syndrome, word = _producer_signature(sites, keys, meter)
            meter.charge()
            representative = representatives.get(syndrome)
            if representative is None:
                workspace.reserve(workspace.bucket_bits)
                meter.charge()
                representatives[syndrome] = word
            else:
                meter.charge()
                difference = word ^ representative
                if difference:
                    yield difference
    if effective % 2:
        for sites in _producer_supports(n, small + 1, meter):
            syndrome, word = _producer_signature(sites, keys, meter)
            meter.charge()
            representative = representatives.get(syndrome)
            if representative is not None:
                meter.charge()
                yield word ^ representative


def _reader_supports(n, weight, meter):
    """Use the standard combination iterator, independently of producer updates."""
    meter.charge(n + 1)
    iterator = combinations(range(n), weight)
    while True:
        meter.charge(1 + weight)
        sites = next(iterator, None)
        if sites is None:
            return
        yield sites


def reader_targets_half(incidence, through, meter, workspace):
    """Regenerate every packed star using direct incidence-parity signatures.

No producer iterator, packed-column construction, elimination or row-space
operation is called. The small table is rebuilt from the supplied code, never
from proof metadata. The odd layer retains even already-covered differences.
    """
    n = len(incidence)
    if not n:
        return
    effective, representatives = min(through, n), {}
    small = effective // 2
    for weight in range((effective + 1) // 2 + 1):
        for sites in _reader_supports(n, weight, meter):
            meter.charge(1 + len(sites))
            syndrome, word = 0, 0
            for site in sites:
                word ^= 1 << site
                for check in incidence[site]:
                    meter.charge()
                    syndrome ^= 1 << check
            meter.charge()
            if syndrome not in representatives:
                if weight <= small:
                    workspace.reserve(workspace.bucket_bits)
                    meter.charge()
                    representatives[syndrome] = word
                continue
            meter.charge()
            difference = word ^ representatives[syndrome]
            if difference:
                yield difference
