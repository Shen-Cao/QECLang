"""Transport checked cyclic rate domains by a common unit on both syndrome seeds.

Positions refer to the supplied census's ordered domain list. A row [i,u,v]
sends the first domain of its group to domain i via x -> x**u; v is the
inverse residue. Both maps preserve support weight and the anchor at zero.
"""
from collections import defaultdict
from math import gcd

from qeclang.algebra.binary import set_bits
from qeclang.algebra.polynomial import poly_gcd, poly_mod


def _divisors(order, domains, budget):
    """Decode bounded labels. The caller has already checked the census itself."""
    if type(order) is not int or not 1 <= order < 2**63 or type(domains) is not list:
        raise ValueError("expected a positive cyclic order and checked rate domains")
    budget.charge(1 + len(domains) + (order if domains else 0))
    values = []
    for domain in domains:
        if (type(domain) is not dict or type(domain.get("divisor")) is not str
                or len(domain["divisor"]) > order // 4 + 3
                or any(type(domain.get(k)) is not int or domain[k] < 1 for k in ("anchored", "total"))):
            raise ValueError("invalid cyclic domain label or population")
        text = domain["divisor"]
        budget.charge(len(text))
        divisor = int(text, 16)
        if divisor <= 0 or divisor.bit_length() > order + 1 or hex(divisor) != text:
            raise ValueError("invalid cyclic divisor mask")
        values.append(divisor)
    return values


def _compatible(domains, divisors, first, index):
    if (divisors[first].bit_length() != divisors[index].bit_length()
            or any(domains[first][k] != domains[index][k] for k in ("anchored", "total"))):
        raise ValueError("unit-related domains have different degrees or populations")


def group_divisors(order, domains, budget):
    """Group a verified census by substitution, taking the least available domain first.

    Each representative scans units in residue order. The gcd of the
    substituted generator and x**order + 1 generates the image ideal, also
    when the modulus has repeated factors. The caller supplies a shared
    ArithmeticBudget; an exhausted scan releases no partial partition.
    """
    divisors = _divisors(order, domains, budget)
    if not divisors:
        return []
    modulus = (1 << order) | 1
    pending = defaultdict(list)
    for index, divisor in enumerate(divisors):
        pending[divisor].append(index)
    groups = []
    for first, divisor in enumerate(divisors):
        if divisor not in pending:
            continue
        group = []
        for unit in range(1 % order, order):
            budget.charge(1 + 2 * order.bit_length())
            if gcd(unit, order) != 1:
                continue
            budget.charge(1 + divisor.bit_count())
            image = 0
            for exponent in set_bits(divisor):
                image ^= 1 << (unit * exponent % order)
            target = poly_gcd(modulus, image, budget=budget)
            indices = pending.pop(target, ())
            if not indices:
                continue
            budget.charge(1 + 2 * order.bit_length() + len(indices))
            inverse = pow(unit, -1, order)
            for index in indices:
                _compatible(domains, divisors, first, index)
                group.append([index, unit, inverse])
            if not pending:
                break
        budget.charge(len(group) * len(group).bit_length())
        group.sort()
        if not group or group[0] != [first, 1 % order, 1 % order]:
            raise ValueError("representative is not a divisor of the cyclic modulus")
        groups.append(group)
    return groups


def _partition(order, size, groups, budget):
    if type(groups) is not list or len(groups) > size:
        raise ValueError("unit group count exceeds domain count")
    budget.charge(1 + len(groups) + size)
    if (any(type(group) is not list or not group for group in groups)
            or sum(map(len, groups)) != size):
        raise ValueError("expected nonempty groups covering every domain once")
    seen = bytearray(size)
    identity = 1 % order
    anchor = -1
    for group in groups:
        previous = -1
        for row in group:
            if type(row) is not list or len(row) != 3 or any(type(v) is not int for v in row):
                raise ValueError("expected a domain index and two integer residues")
            index, unit, inverse = row
            if not previous < index < size or seen[index]:
                raise ValueError("unordered, repeated or out-of-range domain index")
            if previous < 0:
                if index <= anchor or (unit, inverse) != (identity, identity):
                    raise ValueError("each group needs an ordered identity representative")
                anchor = index
            if not (0 <= unit < order and 0 <= inverse < order and unit * inverse % order == identity):
                raise ValueError("invalid unit or inverse residue")
            seen[index] = 1
            previous = index


def _inclusion(source, target, unit, order, budget):
    """Read the source coefficients in order and verify target | source(x**unit) mod f."""
    budget.charge(1 + source.bit_length())
    position = image = 0
    while source:
        if source & 1:
            image ^= 1 << position
        source >>= 1
        position = (position + unit) % order
    if poly_mod(image, target, budget=budget):
        raise ValueError("unit substitution fails the required ideal inclusion")


def check_divisor_groups(order, domains, groups, budget):
    """Verify an explicit partition of a checked census under a fresh ArithmeticBudget.

    Return None on success. Reject malformed or false maps with ValueError
    and propagate WorkLimitExceeded on exhaustion. The two inclusions and
    inverse unit prove equality of the transformed ideals. Separate groups
    may still be equivalent; no orbit discovery or polynomial gcd is needed.
    """
    divisors = _divisors(order, domains, budget)
    _partition(order, len(domains), groups, budget)
    for group in groups:
        first = group[0][0]
        for index, unit, inverse in group:
            _compatible(domains, divisors, first, index)
            _inclusion(divisors[first], divisors[index], unit, order, budget)
            _inclusion(divisors[index], divisors[first], inverse, order, budget)


__all__ = ["group_divisors", "check_divisor_groups"]
