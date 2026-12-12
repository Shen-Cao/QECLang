"""Exact IID Z recovery over all syndromes by convolution of physical sites."""
from fractions import Fraction

from qeclang.algebra import BinaryMatrix
from qeclang.constructions import hypergraph_product, repetition_check
from qeclang.constructions.simplex import simplex_check


def _admit(m, length, numerator, denominator, max_states, max_work, max_bits, max_mass_bits):
    if type(m) is not int or m not in (2, 3) or type(length) is not int or length not in (2, 3, 4):
        raise ValueError("expected m in 2..3 and repetition length in 2..4")
    if (type(numerator) is not int or type(denominator) is not int
            or not 0 < denominator < 2**63 or not 0 <= numerator <= denominator):
        raise ValueError("expected a probability in [0, 1] with bounded integer components")
    p = Fraction(numerator, denominator)
    n = (1 << m) - 1
    sites = n*length + (n-m)*(length-1)
    states = 1 << ((n-m)*length + m)
    mass_bits = sites*(p.denominator-1).bit_length() + 1
    bits = states * (mass_bits + (sites+1).bit_length())
    for name, cap, cost in (("max_states", max_states, states),
                            ("max_work", max_work, sites*states),
                            ("max_mass_bits", max_mass_bits, mass_bits),
                            ("max_bits", max_bits, bits)):
        if type(cap) is not int or not cost <= cap < 2**63:
            raise ValueError(f"{name} must be a bounded integer covering {cost}")
    return sites, states, p


def _convolve(columns, states, p):
    """Pack the logical label below the syndrome, so each row is contiguous."""
    flip, stay = p.numerator, p.denominator-p.numerator
    masses = [0]*states
    minima = [len(columns)+1]*states
    masses[0], minima[0] = 1, 0
    for column in columns:
        # XOR partitions the table into disjoint pairs. Read both old entries
        # before updating either. Minimum weights include zero-probability words.
        for x in range(states):
            y = x ^ column
            if y < x:
                continue
            a, b = masses[x], masses[y]
            masses[x], masses[y] = stay*a + flip*b, stay*b + flip*a
            u, v = minima[x], minima[y]
            minima[x], minima[y] = min(u, v+1), min(v, u+1)
    return masses, minima


def all_syndromes(m, length, *, numerator, denominator, max_states=1_000_000,
                  max_work=100_000_000, max_bits=128_000_000, max_mass_bits=4096):
    """Compute class masses and physical minima for every X syndrome.

    For reduced p = a/d, each mass is a joint probability scaled by d**N.
    Best minimum recovery breaks ties in favor of the most probable class
    containing a lightest word. A strict reversal defeats even that choice.

    One state stores a mass and a weight (including the N+1 sentinel).
    Work charges each state once per site. Bit limits cover the logical
    integer payload of this table, excluding Python object overhead. Output
    rows share those integers. Each mass gets N*(d-1).bit_length()+1 bits.
    """
    sites, states, p = _admit(m, length, numerator, denominator, max_states, max_work,
                              max_bits, max_mass_bits)
    code = hypergraph_product(simplex_check(m), repetition_check(length))
    block = (1 << length) - 1
    labels = tuple(block << (((1 << j)-1)*length) for j in range(m))
    checks = BinaryMatrix(labels + code.hx.rows, code.n)
    if (code.n != sites or checks.nrows != states.bit_length()-1
            or checks.nullspace().row_basis() != code.hz.row_basis()):
        raise ArithmeticError("syndrome and label do not separate Z-stabilizer cosets")
    masses, minima = _convolve(checks.T.rows, states, p)
    total = p.denominator**sites
    if sum(masses) != total or max(minima) > sites:
        raise ArithmeticError("incorrect total mass or unreachable class")

    rows = []
    map_success = best_minimum = reversals = impossible = 0
    classes = 1 << m
    for start in range(0, states, classes):
        weights = minima[start:start+classes]
        joint = masses[start:start+classes]
        rows.append(dict(masses=joint, class_minima=weights))
        lightest = min(weights)
        best = max(joint)
        restricted = max(mass for mass, w in zip(joint, weights, strict=True) if w == lightest)
        map_success += best
        best_minimum += restricted
        reversals += restricted < best
        impossible += best == 0
    return dict(rows=rows, total_mass=total, map_success_mass=map_success,
                best_minimum_success_mass=best_minimum, strict_reversals=reversals,
                impossible_observations=impossible)
