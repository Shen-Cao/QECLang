"""Binary physical checks and labeled row-space elimination for scalar cyclic quotient coordinates."""


def sites(mask):
    while mask:
        bit = mask & -mask
        yield bit.bit_length()-1
        mask ^= bit


def pack(support, n):
    if type(support) is not list or support != sorted(set(support)) or any(type(i) is not int or not 0 <= i < n for i in support):
        raise ValueError("expected canonical global physical support")
    return sum(1 << i for i in support)


def literal_rows(order, a, b):
    def rows(left, right):
        return tuple(sum(1 << ((r+j) % order) for j in left)
                     | sum(1 << (order + (r-j) % order) for j in right) for r in range(order))
    return rows(a, b), rows(b, a)


def paper_rows(order, a, b):
    """The printed positive exponents give the first column of each paper circulant."""
    def block(terms, transpose):
        first_column = set(terms)
        return [sum(1 << j for j in range(order)
                    if ((j-i) if transpose else (i-j)) % order in first_column) for i in range(order)]
    return tuple(x | (y << order) for x, y in zip(block(a, False), block(b, False))), tuple(
        x | (y << order) for x, y in zip(block(b, True), block(a, True)))


def translate(word, delta, order):
    shifted = 0
    for i in sites(word):
        shifted ^= 1 << ((i + delta) % order)
    return shifted


def multiply_by_translates(mask, polynomial, order):
    total = 0
    for j in sites(polynomial):
        total ^= translate(mask, j, order)
    return total


def xor_basis(words, labels=()):
    pivots = {}
    for i, word in enumerate(words):
        left, label = eliminate(pivots, word, labels[i] if labels else 0)
        if left:
            pivots[left.bit_length()-1] = left, label
        elif label:
            raise ArithmeticError("physical logical labels are dependent modulo the stabilizers")
    return pivots


def eliminate(pivots, word, label=0):
    while word:
        row = pivots.get(word.bit_length()-1)
        if row is None:
            break
        word ^= row[0]
        label ^= row[1]
    return word, label


def combine(rows, mask):
    value = 0
    for i in sites(mask):
        value ^= rows[i]
    return value


class Sector:
    def __init__(self, order, own, opposite, chart, code):
        self.order, self.own, self.opposite = order, own, opposite
        self.native = code
        self.d = int(chart["g"], 16).bit_length()-1
        scale = int(chart["F"], 16)
        first = (multiply_by_translates(int(chart["alpha"], 16), scale, order),
                 multiply_by_translates(int(chart["beta"], 16), scale, order))
        second = (int(chart["t_prime"], 16), int(chart["s_prime"], 16))
        self.logical = tuple(translate(u, j, order) | (translate(v, j, order) << order)
                             for u, v in (first, second) for j in range(self.d))
        if any((w & row).bit_count() % 2 for w in self.logical for row in opposite):
            raise ArithmeticError("unit-coordinate physical representative has a syndrome")
        self.rank = len(xor_basis(own))
        self.pivots = xor_basis(own + self.logical, [0]*len(own) + [1 << i for i in range(len(self.logical))])
        if len(self.pivots) + len(xor_basis(opposite)) != 2*order:
            raise ArithmeticError("physical coordinate representatives do not complete the kernel")

    def decode(self, word):
        syndrome = sum(((word & row).bit_count() % 2) << i for i, row in enumerate(self.opposite))
        if syndrome:
            return syndrome, None
        rem, bitmask = eliminate(self.pivots, word)
        if rem:
            raise ArithmeticError("closed word absent from the labeled physical row span")
        return 0, [hex(bitmask & ((1 << self.d)-1)), hex(bitmask >> self.d)]

    def canonical_word(self, coord):
        mask = int(coord[0], 16) | (int(coord[1], 16) << self.d)
        return combine(self.logical, mask)

    def check_boundary(self, word, coordinates, hex_multiplier):
        multiplier = int(hex_multiplier, 16)
        return multiplier.bit_length() <= self.order and self.canonical_word(coordinates) ^ combine(self.own, multiplier) == word
