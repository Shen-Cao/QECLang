"""Finite physical conjugate oracles independent of winding and lattice certificates."""


def pack(sites, width):
    if (type(sites) is not list or len(sites) > width or sites != sorted(set(sites))
            or any(type(i) is not int or not 0 <= i < width for i in sites)):
        raise ValueError("expected canonical support in the physical block")
    return sum(1 << i for i in sites)


def minimum_conjugate(order, a, b, sector, support):
    """Enumerate every half-block mask and exactly join by syndrome and odd intersection."""
    if type(order) is not int or not 2 <= order <= 8 or sector not in ("x", "z"):
        raise ValueError("complete physical half-block census requires order 2..8 and an X or Z sector")
    left, right = (a, b) if sector == "x" else (b, a)
    primary = pack(support, 2*order)
    checks = [sum(1 << ((r + j) % order) for j in left)
              | sum(1 << (order + (r-j) % order) for j in right) for r in range(order)]
    halves = []
    for offset in (0, order):
        best = {}
        mask = (1 << order) - 1
        rows = [(r >> offset) & mask for r in checks]
        sites = (primary >> offset) & mask
        for word in range(1 << order):
            syndrome = sum(((word & row).bit_count() % 2) << i for i, row in enumerate(rows))
            key = (syndrome, (word & sites).bit_count() % 2)
            candidate = (word.bit_count(), word << offset)
            if key not in best or candidate < best[key]:
                best[key] = candidate
        halves.append(best)
    minimum = None
    joins = 0
    for (syndrome, parity), (left_weight, left_word) in halves[0].items():
        other = halves[1].get((syndrome, 1 - parity))
        if other is not None:
            joins += 1
            right_weight, right_word = other
            candidate = left_weight + right_weight, left_word | right_word
            if minimum is None or candidate < minimum:
                minimum = candidate
    if minimum is None:
        raise ValueError("primary has no physical conjugate")
    weight, word = minimum
    if (word & primary).bit_count() % 2 != 1 or any((word & row).bit_count() % 2 for row in checks):
        raise ArithmeticError("conjugate oracle returned an invalid physical witness")
    return {"method": "complete_half_block_join", "weight": weight, "witness": hex(word),
            "half_masks": 2*(1 << order), "matched_signatures": joins}


def disjoint_lower_bound(code, sector, support):
    """Lower bound via disjoint equivalent translates of the given 102-lift primary."""
    if code.n != 204 or sector not in ("x", "z"):
        raise ValueError("disjoint-translate control is fixed to order 102")
    order = 102
    same = code.hx if sector == "x" else code.hz
    primary = pack(support, code.n)
    used = 0
    for shift in range(0, order, 2):
        moved = sum(1 << ((i // order)*order + (i % order + shift) % order) for i in support)
        if (used & moved) or not same.contains(moved ^ primary):
            raise ValueError("translated primaries were not disjoint stabilizer-equivalent operators")
        used |= moved
    return {"method": "packed_disjoint_equivalent_primaries", "weight_lower_bound": order//2,
            "sites_covered": used.bit_count(), "checked_translates": order//2}
