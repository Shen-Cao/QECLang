"""Signed physical replay and exact amplitude projections for two four-site blocks."""

from fractions import Fraction
from itertools import combinations, product

from measurement_checks import amplitudes as amp
from port_checks import reader as ports
from port_checks.reader import check
from qeclang.algebra import BinaryMatrix
from qeclang.codes import Pauli

BARE = (0, 1, 4, 5)


def _rank(ops):
    return BinaryMatrix(tuple(op.x | op.z << 8 for op in ops), 16).rank()


def _label(op):
    return ports._describe(op, 8)["label"]


def _inverse(gates):
    return [["S_DAG" if name == "S" else name, *qs] for name, *qs in reversed(gates)]


def _basis(code, frame):
    stabs = []
    for shift in (0, 4):
        stabs.extend([Pauli(code.hx.rows[0] << shift, 0), Pauli(0, code.hz.rows[0] << shift)])

    def reps(matrix):
        return [sum(1 << (q + shift) for q in row) for shift in (0, 4) for row in matrix.rows]

    logical = [Pauli(x, 0) for x in reps(frame.x_logicals)]
    logical += [Pauli(0, z) for z in reps(frame.z_logicals)]
    return stabs, logical


def _action(stabs, logical, encoder, phase):
    bare = [Pauli(0, 1 << q) for q in (2, 3, 6, 7)]
    bare += [Pauli(1 << q, 0) for q in BARE] + [Pauli(0, 1 << q) for q in BARE]
    encoded = [ports._push(op, encoder) for op in bare]
    check(encoded[:4] == stabs and _rank(stabs) == 4, "encoded_checks")
    check(encoded[4:8] == logical[:4], "encoded_x")
    check(
        encoded[8:] == [z * stabs[i // 2 * 2 + 1] for i, z in enumerate(logical[4:])], "encoded_z"
    )

    # W acts on the standard representatives. An encoded Z also carries Gz.
    basis = stabs + logical
    rotated = [ports._push(op, phase) for op in basis]
    check(rotated[:4] == [stabs[0] * stabs[1], *stabs[1:]], "phase_checks")
    goals = ["-XZII", "-ZXII", "IIXI", "IIIX", "ZIII", "IZII", "IIZI", "IIIZ"]
    expected = [ports.substitute(Pauli.from_label(name), logical) for name in goals]
    check(rotated[4:] == expected, "phase_action")
    solve = ports._coordinates(basis, 8)
    for op, image in zip(bare, encoded, strict=True):
        coeff = solve(image)
        check(ports._product(coeff, basis) == image, "encoder_sign")
        check(ports._push(op, encoder + phase) == ports._product(coeff, rotated), "composition")
    return dict(
        encode_images=[ports._describe(g, 8) for g in encoded],
        phase_images=[ports._describe(g, 8) for g in rotated],
    )


def _axes(stabs, logical, parity):
    xa, xb, xc, xd, za, zb, zc, zd = logical
    pairs = [(xa, za * zc), (xb, zb), (xd, zd)]
    axes = [(x, Pauli(0, 0, 1) * x * z, z) for x, z in pairs]
    check(parity == xa * xc and not parity.commutes(zc), "joint_x")
    check(parity * parity == Pauli(0, 0), "involution")
    group = stabs + [parity]
    check(all(a.commutes(b) for a, b in combinations(group, 2)), "centralizer")
    for i, triple in enumerate(axes):
        for a in triple:
            check(all(a.commutes(g) for g in group), "sector")
            for j, other in enumerate(axes):
                check(all(a.commutes(b) == (i != j or a == b) for b in other), "pairing")
    ranks = [_rank(stabs), _rank(group), _rank(group + [a for pair in pairs for a in pair])]
    check(ranks == [4, 5, 11], "complete_frame")
    return axes, ranks


def _correction(branch, stabs, parity, panel, zc):
    s, gates = branch["s"], branch["gates"]
    frame = zc if s else Pauli(0, 0)
    signed = Pauli(0, 0, 2 * s) * parity
    check(ports._push(signed, gates) == frame * signed * frame == parity, "sector_flip")
    inverse = _inverse(gates)
    for op in stabs + panel:
        check(ports._push(op, inverse) == frame * op * frame == op, "remaining_sign")
    check(branch["frame"] == _label(frame), "frame")
    return dict(
        s=s,
        before=_label(signed),
        applied=_label(frame),
        after=_label(parity),
        ready=branch["end"],
        pending=[],
    )


def _pure(group, panel, values):
    """Pick three additional generators, then check signs of dependent Paulis."""
    check(values[0] == 1 and sum(v * v for v in values) == 8, "purity")
    fixed = [Pauli(0, 0, 2 if v < 0 else 0) * op for v, op in zip(values, panel, strict=True) if v]
    check(all(a.commutes(b) for a, b in combinations(group + fixed, 2)), "state_pairing")
    basis = list(group)
    for op in fixed:
        if _rank(basis + [op]) > len(basis):
            basis.append(op)
    check(len(basis) == 8, "state_rank")
    solve = ports._coordinates(basis, 8)
    for op in fixed:
        check(op == ports._product(solve(op), basis), "state_sign")


def _bare(label, name):
    state = dict(zip(BARE, name, strict=True))
    value = 1 if label[0] == "+" else -1
    for q, axis in enumerate(label[1:]):
        if axis != "I":
            value *= {"X": {"+": 1}, "Y": {"i": 1}, "Z": {"0": 1, "1": -1}}[axis].get(
                state.get(q, "0"), 0
            )
    return value


def _project(name, moments):
    mean, *pairs = (_bare(label, name) for label in moments)
    for s in (0, 1):
        t = (-1) ** s
        den = 1 + t * mean
        values = None
        if den:
            nums = [a + t * b for a, b in zip(pairs[::2], pairs[1::2], strict=True)]
            check(all(n in (-den, 0, den) for n in nums), "projected_moment")
            values = [n // den for n in nums]
        yield Fraction(den, 2), values


def _amplitudes(name, data, meter):
    state = {0: amp.ONE}
    for q, letter in zip(BARE, name, strict=True):
        bits = {"0": (0,), "1": (1,), "+": (0, 1), "i": (0, 1)}[letter]
        state = {
            word | bit << q: amp._turn(value, bit if letter == "i" else 0)
            for word, value in state.items()
            for bit in bits
        }
    v = amp._apply(state, data)
    norm = amp._norm(v)
    check(norm == 1 << (2 + sum(c in "+i" for c in name)), "data_norm")
    joint = amp._apply(v, meter)
    check(amp._norm(joint) == 4 * norm, "meter_norm")
    kets = []
    for s in (0, 1):
        ket = {w & 255: z for w, z in joint.items() if w >> 8 == s}
        for x in range(256):
            a, b = v.get(x, amp.ZERO)
            c, d = v.get(x ^ 153, amp.ZERO)
            t = (-1) ** s
            check(ket.get(x, amp.ZERO) == (a + t * c, b + t * d), "meter_projection")
        kets.append(ket)
    real = imag = 0
    for x, (a, b) in kets[0].items():
        c, d = kets[1].get(x, amp.ZERO)
        real += a * c + b * d
        imag += a * d - b * c
    check(real == imag == 0, "orthogonal")
    return 4 * norm, kets


def _truth(data, meter, branches, stabs, parity, panel):
    # F_s fixes every panel member under signed conjugation (checked above).
    inverse = _inverse(data)
    ops = [parity] + [o for q in panel for o in (q, parity * q)]
    moments = [_label(ports._push(op, inverse)) for op in ops]
    truth = []
    for letters in product("01+i", repeat=4):
        name = "".join(letters)
        total, kets = _amplitudes(name, data, meter)
        rows = []
        mass = Fraction()
        for s, (p, expected) in enumerate(_project(name, moments)):
            ket = kets[s]
            weight = amp._norm(ket)
            check(Fraction(weight, total) == p, "born")
            mass += p
            before = after = None
            if weight:
                before, after = [], []
                corrected = amp._apply(ket, branches[s]["gates"])
                for state, sign, target in ((ket, (-1) ** s, before), (corrected, 1, after)):
                    check(amp._norm(state) == weight, "correction_norm")
                    check(all(amp._moment(state, g, weight) == 1 for g in stabs), "branch_checks")
                    eigen = amp._moment(state, parity, weight)
                    values = [amp._moment(state, q, weight) for q in panel]
                    check(eigen == sign and values == expected, "branch_moments")
                    _pure(stabs + [Pauli(0, 0, 2 if sign < 0 else 0) * parity], panel, values)
                    target.extend([eigen, *values])
            rows.append(
                dict(s=s, probability=[p.numerator, p.denominator], before=before, after=after)
            )
        check(mass == 1 and len(rows) == 2, "branch_mass")
        truth.append(dict(input=name, branches=rows))
    return truth


def replay(code, frame, program):
    stabs, logical = _basis(code, frame)
    first, second, phase, opened, coupled, closed, _ = (row[4] for row in program["events"])
    encoder = first + second
    data, meter = encoder + phase, opened + coupled + closed
    action = _action(stabs, logical, encoder, phase)
    z8 = Pauli(0, 256)
    pulled = ports._push(z8, _inverse(meter))
    parity = pulled * z8
    check(_label(parity) == "+XIIXXIIX" and parity.x == 153 and parity.z == 0, "meter_axis")
    check(ports._push(pulled, _inverse(data)) == Pauli.from_label("-XZIZXIIIZ"), "input_axis")
    axes, ranks = _axes(stabs, logical, parity)
    options = [(Pauli(0, 0), *triple) for triple in axes]
    panel = [a * b * d for a, b, d in product(*options)]
    branches = program["branches"]
    corrections = [_correction(b, stabs, parity, panel, logical[6]) for b in branches]
    instrument = dict(
        stabilizers=list(map(_label, stabs)),
        meter_pullback=ports._describe(pulled, 9)["label"],
        parity=_label(parity),
        axes=[dict(zip("XYZ", map(_label, t), strict=True)) for t in axes],
        ranks=ranks,
        logical_counts=[8 - r for r in ranks[:2]],
        corrections=corrections,
    )
    truth = _truth(data, meter, branches, stabs, parity, panel)
    return action, instrument, truth
