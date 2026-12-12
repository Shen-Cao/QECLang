"""Integer certificates excluding small completions of a binary syndrome."""
from qeclang.algebra import BinaryMatrix
from qeclang.algebra.binary import set_bits
from qeclang.analysis.certificate_io import presentation_fingerprint


SCHEMA = "qeclang.coverage_cut.v1"
_FIELDS = ("schema", "source", "syndrome", "forbidden", "remaining", "child", "capacity", "prices")


def _natural(value, name):
    if type(value) is not int or not 0 <= value < 2**63:
        raise ValueError(f"{name} must be a nonnegative bounded integer")
    return value


def _admit(checks, syndrome, forbidden, remaining, child, max_axis, max_bits):
    if not isinstance(checks, BinaryMatrix):
        raise ValueError("expected a packed BinaryMatrix")
    m, n = checks.shape
    if max(m, n) > _natural(max_axis, "max_axis"):
        raise ValueError("coverage cut exceeds max_axis")
    # Packed input, syndrome, forbidden and temporary row masks, prices
    # and one column-load array or two column-count arrays.
    bits = m*n + m + 2*n + 63*m + n*max(63, 2*m.bit_length())
    if bits > _natural(max_bits, "max_bits"):
        raise ValueError("coverage cut exceeds max_bits")
    for name, value, width in (("syndrome", syndrome, m), ("forbidden", forbidden, n)):
        if type(value) is not int or value < 0 or value.bit_length() > width:
            raise ValueError(f"{name} exceeds its binary width")
    if _natural(remaining, "remaining") > n:
        raise ValueError("remaining exceeds physical width")
    if child is not None:
        if _natural(child, "child") >= n or (forbidden >> child) & 1 or not remaining:
            raise ValueError("child requires an eligible site and a positive remaining allowance")


def _binding(checks, syndrome, forbidden, remaining, child):
    return dict(schema=SCHEMA, source=presentation_fingerprint(checks), syndrome=hex(syndrome),
                forbidden=hex(forbidden), remaining=remaining, child=child)


def certify_coverage_cut(checks, syndrome, *, forbidden=0, remaining, child=None,
                         max_axis=4096, max_bits=8_000_000):
    """Return a reproducible price proof or None if this test cannot make a cut.

    remaining counts available sites before selecting the optional child.
    The producer sets prices as in coverage_pruning, using explicit column
    degrees and counts. A violated check with no available site is a separate
    immediate contradiction. The bit cap excludes Python and hashing overhead.
    """
    _admit(checks, syndrome, forbidden, remaining, child, max_axis, max_bits)
    if not syndrome:
        return None
    degree = [0]*checks.ncols
    hits = [0]*checks.ncols
    for i, row in enumerate(checks.rows):
        for j in set_bits(row):
            degree[j] += 1
        if (syndrome >> i) & 1:
            eligible = row & ~forbidden
            if not eligible:
                return None
            for j in set_bits(eligible):
                hits[j] += 1
    capacity = 12*min(syndrome.bit_count(), max(degree))
    prices = [0]*checks.nrows
    demand = 0
    for i in set_bits(syndrome):
        row = checks.rows[i]
        top = max(hits[j] for j in set_bits(row & ~forbidden))
        prices[i] = capacity//top if top < 5 else 12
        if child is None or not (row >> child) & 1:
            demand += prices[i]
    if demand <= (remaining-int(child is not None))*capacity:
        return None
    return {**_binding(checks, syndrome, forbidden, remaining, child), "capacity": capacity, "prices": prices}


def check_coverage_cut(checks, syndrome, record, *, forbidden=0, remaining, child=None,
                       max_axis=4096, max_bits=8_000_000):
    """Verify a supplied dual inequality under independently chosen node and limits.

    A completion hits every violated check. No eligible column may account
    for more than capacity in total row price. A designated child consumes
    one site and can remove only prices on rows incident to that site.
    Prices need not have been derived by any particular search algorithm.
    """
    _admit(checks, syndrome, forbidden, remaining, child, max_axis, max_bits)
    if (type(record) is not dict or len(record) != len(_FIELDS)
            or any(type(key) is not str or key not in _FIELDS for key in record)):
        raise ValueError("invalid coverage certificate fields")
    binding = _binding(checks, syndrome, forbidden, remaining, child)
    if any(type(record[k]) is not type(value) or record[k] != value for k, value in binding.items()):
        raise ValueError("coverage certificate belongs to a different presentation or node")
    capacity = _natural(record["capacity"], "capacity")
    prices = record["prices"]
    if not capacity or type(prices) is not list or len(prices) != checks.nrows:
        raise ValueError("expected a positive capacity and one price per check")
    loads = [0]*checks.ncols
    total = paid = 0
    for i, price in enumerate(prices[:checks.nrows]):
        _natural(price, "price")
        if not (syndrome >> i) & 1:
            if price:
                raise ValueError("satisfied checks must have zero price")
            continue
        sites = checks.rows[i] & ~forbidden
        if not sites:
            raise ValueError("violated check has no eligible site")
        total += price
        if child is not None and (sites >> child) & 1:
            paid += price
        for j in set_bits(sites):
            loads[j] += price
            if loads[j] > capacity:
                raise ValueError("eligible column exceeds capacity")
    if total - paid <= (remaining-int(child is not None))*capacity:
        raise ValueError("row prices do not establish a strict cutoff")
    return True


__all__ = ["SCHEMA", "certify_coverage_cut", "check_coverage_cut"]
