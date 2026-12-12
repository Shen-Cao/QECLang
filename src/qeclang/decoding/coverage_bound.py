"""Integer dual weights for the set cover induced by a residual syndrome."""


def coverage_bits(n, m, radius):
    """Scratch for five site and row masks, violated indices and one prune mask per depth."""
    return 5*(n+m) + m*m.bit_length() + (radius+1)*n


def coverage_pruning(rows, columns, violated, forbidden, degree, remaining, choices):
    """Return a mask of impossible children, or None to close the whole node.

    Each available site j can cover c_j violated rows. Charge each row
    1 / max(c_j) over sites meeting it. Thus the charge covered by any
    single site is at most one. For counts >= 5, using the global upper
    bound D instead of the exact maximum only decreases the row charge.
    Multiply by 12*D so every comparison is exact.

    A completion must cover every violated row, even if new violations
    arise. After choosing site j the untouched rows alone must fit within
    the remaining budget. Their current prices are still valid since the
    eligible set can only shrink.
    """
    one = two = three = four = five = 0
    for i in violated:
        row = rows[i] & ~forbidden
        # Update from high to low so this row contributes at most once.
        five |= four & row
        four |= three & row
        three |= two & row
        two |= one & row
        one |= row

    upper = min(degree, len(violated))
    unit = 12*upper
    prices = (unit, 6*upper, 4*upper, 3*upper, 12)
    ceiling = remaining*unit
    masks = [0]*5
    total = 0
    for i in violated:
        row = rows[i]
        if row & five:
            tier = 4
        elif row & four:
            tier = 3
        elif row & three:
            tier = 2
        elif row & two:
            tier = 1
        else:
            tier = 0
        total += prices[tier]
        if total > ceiling:
            return None
        masks[tier] |= 1 << i

    deficit = total - (ceiling - unit)
    if deficit <= 0:
        return 0
    a, b, c, d, e = masks
    blocked = 0
    for site in choices:
        column = columns[site]
        covered = (unit*(column & a).bit_count() + prices[1]*(column & b).bit_count()
                   + prices[2]*(column & c).bit_count() + prices[3]*(column & d).bit_count()
                   + 12*(column & e).bit_count())
        if covered < deficit:
            blocked |= 1 << site
    return blocked
