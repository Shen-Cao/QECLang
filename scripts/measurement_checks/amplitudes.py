"""Exact computational-basis cross-check, independent of Clifford propagation.

Each coefficient is a pair of integers. All omitted square roots are
common to the whole ket. Norms and moments use the same squared scale.
"""

from fractions import Fraction

from port_checks.reader import check
from static_checks.contract import require

LIMIT = 256
ZERO = (0, 0)
ONE = (1, 0)


def _turn(pair, phase):
    a, b = pair
    return ((a, b), (-b, a), (-a, -b), (b, -a))[phase % 4]


def _input(name):
    # Nonzero basis amplitudes as (bit, power of i).
    choices = {
        "0": [(0, 0)],
        "1": [(1, 0)],
        "+": [(0, 0), (1, 0)],
        "-": [(0, 0), (1, 2)],
        "i": [(0, 0), (1, 1)],
        "j": [(0, 0), (1, 3)],
    }
    state = {0: ONE}
    for site, letter in zip((0, 7), name, strict=True):
        state = {
            word | bit << site: _turn(value, phase)
            for word, value in state.items()
            for bit, phase in choices[letter]
        }
    return state


def _apply(state, gates):
    for gate, q, *other in gates:
        bit = 1 << q
        if gate == "H":
            out = {}
            for word in {w & ~bit for w in state}:
                a, b = state.get(word, ZERO)
                c, d = state.get(word | bit, ZERO)
                out[word] = (a + c, b + d)
                out[word | bit] = (a - c, b - d)
            state = {w: v for w, v in out.items() if v != ZERO}
        elif gate == "CX":
            target = 1 << other[0]
            state = {w ^ target if w & bit else w: v for w, v in state.items()}
        elif gate == "X":
            state = {w ^ bit: v for w, v in state.items()}
        else:
            phase = {"S": 1, "S_DAG": -1}[gate]
            state = {w: _turn(v, phase) if w & bit else v for w, v in state.items()}
        require(len(state) <= LIMIT, "amplitude_limit", "budget_exhausted")
    return state


def _norm(state):
    return sum(a * a + b * b for a, b in state.values())


def _moment(state, op, norm):
    real = imag = 0
    for word, value in state.items():
        a, b = _turn(value, op.phase + 2 * (word & op.z).bit_count())
        c, d = state.get(word ^ op.x, ZERO)
        real += a * c + b * d
        imag += b * c - a * d
    check(imag == 0 and real in (-norm, 0, norm), "non_stabilizer_moment")
    return real // norm


def cross_check(name, data_gates, couplings, branches, stabs, parity, axes):
    """Project the actual meter and compare each data ket with the Lüders projection."""
    data = _apply(_input(name), data_gates)
    total = _norm(data)
    check(
        total == 1 << (sum(c in "+-ij" for c in name) + sum(g[0] == "H" for g in data_gates)),
        "normalization",
    )
    joint = _apply(data, couplings)
    check(_norm(joint) == total, "interaction_norm")
    rows = []
    for s, branch in enumerate(branches):
        # A single fixed high bit in each projection gives |s> tensor a
        # pure data vector. Equality of amplitudes also excludes hidden phases.
        ket = {w & 0x3FFF: v for w, v in joint.items() if w >> 14 == s}
        check(
            ket == {w: v for w, v in data.items() if (w & parity.z).bit_count() % 2 == s},
            "meter_projection",
        )
        weight = _norm(ket)
        prob = Fraction(weight, total)

        def values(state):
            if not weight:
                return None
            check(_norm(state) == weight, "correction_norm")
            check(all(_moment(state, op, weight) == 1 for op in stabs), "branch_stabilizer")
            return [_moment(state, op, weight) for op in (parity, *axes)]

        rows.append(
            dict(
                s=s,
                probability=[prob.numerator, prob.denominator],
                before=values(ket),
                after=values(_apply(ket, branch["gates"])),
            )
        )
    return rows
