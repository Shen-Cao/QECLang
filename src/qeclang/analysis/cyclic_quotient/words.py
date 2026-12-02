"""Canonical GF(2)[x] words, cyclic products and bounded exact division."""
from qeclang.algebra.polynomial import WorkLimitExceeded, poly_divmod, poly_inverse_mod, poly_mod, poly_mul


def decode_word(text, max_degree):
    """Read a canonical lower-case hexadecimal word with an inclusive degree limit."""
    if type(text) is not str or not text.startswith("0x") or len(text) < 3:
        raise ValueError("polynomial must be a canonical lowercase hexadecimal string")
    if len(text)-2 > max(1, max_degree//4+1):
        raise WorkLimitExceeded("polynomial exceeds its degree limit")
    if (len(text) > 3 and text[2] == "0") or any(c not in "0123456789abcdef" for c in text[2:]):
        raise ValueError("noncanonical hexadecimal polynomial")
    word = int(text, 16)
    if word.bit_length()-1 > max_degree:
        raise WorkLimitExceeded("polynomial exceeds its degree limit")
    return word


def cyclic_mul(left, right, modulus, budget):
    """Multiply in the admitted cyclic ring, using the caller's shared budget."""
    return poly_mod(poly_mul(left, right, budget=budget), modulus, budget=budget)


def exact_div(left, right, budget):
    if not right:
        raise ValueError("division by zero polynomial")
    quotient, remainder = poly_divmod(left, right, budget=budget)
    if remainder:
        raise ValueError("inexact polynomial division")
    return quotient


def coprime_bezout(left, right, budget):
    """Return canonical coefficients u,v satisfying u*left + v*right = 1."""
    budget.charge()
    if right == 0:
        if left != 1:
            raise ValueError("noncoprime Bezout inputs")
        return 1, 0
    if right == 1:
        return 0, 1
    u = poly_inverse_mod(left, right, budget=budget)
    return u, exact_div(1 ^ poly_mul(u, left, budget=budget), right, budget)


def star(value, order, budget):
    """Apply x -> x^(-1) to a polynomial in canonical cyclic representatives."""
    if value < 0 or value.bit_length() > order:
        raise ValueError("cyclic involution requires a canonical representative")
    result = 0
    while value:
        budget.charge()
        bit = value & -value
        result |= 1 << ((1-bit.bit_length()) % order)
        value ^= bit
    return result
