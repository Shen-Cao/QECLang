"""Signed physical action and exact, two-dimensional conditional channels."""

from dataclasses import dataclass
from fractions import Fraction
from math import lcm

from port_checks import reader as ports
from port_checks.contract import digest
from port_checks.reader import check
from qeclang.codes import Pauli
from static_checks.contract import require


@dataclass(frozen=True)
class Scalar:
    """a + b√2 + i(c + d√2). Only rational scaling is needed for normalization."""

    a: Fraction = Fraction()
    b: Fraction = Fraction()
    c: Fraction = Fraction()
    d: Fraction = Fraction()

    def __post_init__(self):
        for n in (self.a, self.b, self.c, self.d):
            require(
                type(n) in (int, Fraction)
                and max(n.numerator.bit_length(), n.denominator.bit_length()) <= 256,
                "arithmetic",
                "budget_exhausted",
            )

    def __add__(self, v):
        return Scalar(self.a + v.a, self.b + v.b, self.c + v.c, self.d + v.d)

    def __sub__(self, v):
        return Scalar(self.a - v.a, self.b - v.b, self.c - v.c, self.d - v.d)

    def conj(self):
        return Scalar(self.a, self.b, -self.c, -self.d)

    def __mul__(self, v):
        a, b, c, d = self.a, self.b, self.c, self.d
        e, f, g, h = v.a, v.b, v.c, v.d
        return Scalar(
            a * e + 2 * b * f - c * g - 2 * d * h,
            a * f + b * e - c * h - d * g,
            a * g + 2 * b * h + c * e + 2 * d * f,
            a * h + b * g + c * f + d * e,
        )

    def __truediv__(self, v):
        # Conjugate i, then √2. The resulting norm is rational.
        norm = v * v.conj()
        factor = v.conj() * Scalar(norm.a, -norm.b)
        denominator = (v * factor).rational()
        check(denominator != 0, "zero_divisor")
        return self * factor * Scalar(1 / denominator)

    def rational(self):
        check(not (self.b or self.c or self.d), "not_rational")
        return Fraction(self.a)

    def parts(self):
        def pair(x, y):
            den = lcm(x.denominator, y.denominator)
            return [int(x * den), int(y * den), den]

        return [pair(self.a, self.b), pair(self.c, self.d)]

    def real(self):
        check(not (self.c or self.d), "not_real")
        return self.parts()[0]


ZERO, ONE, IMAG = Scalar(), Scalar(1), Scalar(c=1)
H = Scalar(b=Fraction(1, 2))
OMEGA = H * (ONE + IMAG)
MAGIC = (H, H * OMEGA)


def _diag(a, b):
    return ((a, ZERO), (ZERO, b))


def _adj(a):
    return tuple(tuple(x.conj() for x in col) for col in zip(*a, strict=True))


def _mul(a, b):
    return tuple(tuple(x * u + y * v for u, v in zip(*b, strict=True)) for x, y in a)


def _scale(c, a):
    return tuple(tuple(c * v for v in row) for row in a)


def _encode(a):
    return [[z.parts() for z in row] for row in a]


def physical(instrument, gates):
    """Replay both Clifford parts using the signed output of the parent reader."""

    def op(row):
        return Pauli(row["x"], row["z"], row["phase"])

    x, y, z = map(op, instrument["axes"])
    group = [op(row) for row in (*instrument["stabilizers"], instrument["parity"])]
    solve = ports._coordinates(group, 14)
    cx, phase = gates["cx"], gates["if_one"]
    ax, az = Pauli(1 << 15, 0), Pauli(0, 1 << 15)
    images = [ports._push(g, cx) for g in [*group, x, y, z, ax, az]]
    check(images == [*group, x * ax, y * ax, z, ax, z * az], "controlled_action")
    check(ports._push(az, reversed(cx)) == z * az, "meter_axis")
    transformed = [ports._push(g, phase) for g in group]
    for g in transformed:
        check(g == ports._product(solve(g), group), "phase_stabilizer")
    rotated = [ports._push(g, phase) for g in (x, y, z)]
    check(rotated == [y, Pauli(0, 0, 2) * x, z] and transformed[-1] == group[-1], "phase_action")
    return dict(
        gates_sha256=digest(gates),
        cx_images=[ports._describe(g, 16) for g in images],
        phase_images=[ports._describe(g, 14) for g in transformed + rotated],
    )


def _channels(action):
    # In the checked frame, X' -> Y' and Z' -> Z' fix diag(1,i) up to phase.
    # The controlled flip selects resource amplitude (data bit xor outcome).
    check(sum((v.conj() * v for v in MAGIC), ZERO) == ONE, "magic_norm")
    channels = []
    action["outcomes"] = []
    for m in range(2):
        k = _diag(*(MAGIC[u ^ m] for u in range(2)))
        correction = _diag(ONE, IMAG if m else ONE)
        corrected = _mul(correction, k)
        gram = _mul(_adj(k), k)
        check(gram == _diag(H * H, H * H), "born")
        check(corrected == _scale(MAGIC[m], _diag(ONE, OMEGA)), "positive_t")
        action["outcomes"].append(
            dict(
                m=m,
                k=_encode(k),
                gram=_encode(gram),
                correction=_encode(correction),
                corrected=_encode(corrected),
                projected_meter=m,
                pending=[],
            )
        )
        channels.append((k, correction))
    return channels


def _moments(rho):
    (a, b), (c, d) = rho
    check(rho == _adj(rho) and a + d == ONE and _mul(rho, rho) == rho, "pure_state")
    return [v.real() for v in (b + c, IMAG * (b - c), a - d)]


def _branch(pole, ps, m, k, correction):
    x, y, z = pole
    rho = _scale(H * H, ((Scalar(1 + z), Scalar(x, c=-y)), (Scalar(x, c=y), Scalar(1 - z))))
    out = _mul(_mul(k, rho), _adj(k))
    mass = (out[0][0] + out[1][1]).rational()
    check(mass == Fraction(1, 2), "projection")
    before = _scale(ONE / Scalar(mass), out)
    after = _mul(_mul(correction, before), _adj(correction))

    # Second representation: prepare a pole, permute the four amplitudes,
    # project the resource and compare the normalized data outer product.
    ket = (ONE, ZERO) if z == 1 else (ZERO, ONE) if z else (H, H * Scalar(x, c=y))
    a, b, c, d = [u * v for u in ket for v in MAGIC]
    joint = ((a, b), (d, c))
    projected = tuple(tuple(v if i == m else ZERO for i, v in enumerate(row)) for row in joint)
    check(all(row[1 - m] == ZERO for row in projected), "meter_factor")
    u, v = (row[m] for row in projected)
    check((u.conj() * u + v.conj() * v).rational() == mass, "vector_mass")
    for vector, want in [((u, v), before), ((u, IMAG * v if m else v), after)]:
        outer = tuple(tuple(t * r.conj() for r in vector) for t in vector)
        check(_scale(Scalar(2), outer) == want, "vector_state")
    return dict(
        m=m,
        conditional=[mass.numerator, mass.denominator],
        joint_given_supply=[(ps * mass).numerator, (ps * mass).denominator],
        before_xyz=_moments(before),
        after_xyz=_moments(after),
        phase_gate_count=7 * m,
    )


def replay(parent, gates):
    instrument = parent["instrument"]
    ready = [b["ready"] for b in instrument["corrections"]]
    check(
        ready == [138, 141]
        and all(b["after"] == instrument["parity"] for b in instrument["corrections"]),
        "parent_closure",
    )
    frame = dict(
        stabilizers=instrument["stabilizers"],
        parity=instrument["parity"],
        axes=instrument["axes"],
        rank=instrument["rank_branch"],
        k=instrument["k_branch"],
        ready=ready,
    )
    action = physical(instrument, gates)
    channels = _channels(action)
    ideal = []
    for row in parent["truth"]:
        for s, branch in enumerate(row["branches"]):
            ps = Fraction(*branch["probability"])
            state = branch["after"]
            outcomes = None
            if ps:
                check(state[0] == 1, "positive_sector")
                outcomes = [
                    _branch(state[1:], ps, m, *channel) for m, channel in enumerate(channels)
                ]
                check(outcomes[0]["after_xyz"] == outcomes[1]["after_xyz"], "closure")
            ideal.append(
                dict(
                    input=row["input"],
                    s=s,
                    p_s=branch["probability"],
                    ready=ready[s] if ps else None,
                    after=state,
                    outcomes=outcomes,
                )
            )
    return frame, action, ideal
