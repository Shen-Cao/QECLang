"""Exact small-product posteriors by enumerating physical Z-stabilizer cosets."""
from fractions import Fraction

from qeclang.algebra import BinaryMatrix
from qeclang.constructions import hypergraph_product, repetition_check
from qeclang.constructions.simplex import simplex_check


def _admit(m, syndrome, length, numerator, denominator, max_words):
    if type(m) is not int or m not in (2, 3) or type(length) is not int or length not in (2, 3, 4):
        raise ValueError("expected m in 2..3 and repetition length in 2..4")
    n = (1 << m) - 1
    checks = (n-m)*length
    sites = n*length + (n-m)*(length-1)
    # Hx has independent rows. Charge the entire syndrome fiber before setup.
    words = 1 << (sites-checks)
    if type(max_words) is not int or not words <= max_words < 2**63:
        raise ValueError("max_words must be a bounded integer covering the syndrome fiber")
    if (type(numerator) is not int or type(denominator) is not int
            or not 0 < denominator < 2**63 or not 0 <= numerator <= denominator):
        raise ValueError("expected a probability in [0, 1] with bounded integer components")
    p = Fraction(numerator, denominator)
    if sites*(p.denominator-1).bit_length() + 1 > 4096:
        raise ValueError("probability powers exceed 4096 bits")
    if type(syndrome) not in (list, tuple) or len(syndrome) > checks:
        raise ValueError("expected a list or tuple of violated X-check indices")
    last = -1
    sx = 0
    for i in syndrome:
        if type(i) is not int or not last < i < checks:
            raise ValueError("X-check indices must be strictly increasing and in range")
        sx |= 1 << i
        last = i
    return sx, words, p


def _spectrum(word, basis, sites):
    """In Gray order, step i toggles the generator at its lowest set bit."""
    counts = [0] * (sites+1)
    counts[word.bit_count()] = 1
    for i in range(1, 1 << len(basis)):
        word ^= basis[(i & -i).bit_length()-1]
        counts[word.bit_count()] += 1
    return counts


def posterior_oracle(m, syndrome, length, *, numerator, denominator, max_words=2_000_000):
    """Return class spectra and masses, indexed by the packed VV parity label.

    Each word in the physical syndrome fiber costs one unit of max_words.
    For reduced p = a/d, masses have the common denominator d**N omitted.
    """
    sx, words, p = _admit(m, syndrome, length, numerator, denominator, max_words)
    code = hypergraph_product(simplex_check(m), repetition_check(length))
    block = (1 << length) - 1
    labels = tuple(block << (((1 << j)-1)*length) for j in range(m))
    equations = BinaryMatrix(code.hx.rows + labels, code.n)
    stabilizers = code.hz.row_basis()
    if (equations.nullspace().row_basis() != stabilizers
            or 1 << (m+stabilizers.nrows) != words):
        raise ArithmeticError("syndrome and label do not separate Z-stabilizer cosets")
    a, d = p.numerator, p.denominator
    factors = [a**w * (d-a)**(code.n-w) for w in range(code.n+1)]
    spectra, minima, masses = [], [], []
    for label in range(1 << m):
        rhs = sx | (label << code.hx.nrows)
        word = equations.solve(rhs)
        counts = _spectrum(word, stabilizers.rows, code.n)
        spectra.append(counts)
        minima.append(next(w for w, count in enumerate(counts) if count))
        masses.append(sum(count * factor for count, factor in zip(counts, factors, strict=True)))
    return dict(masses=masses, class_minima=minima, spectra=spectra, words=words)
