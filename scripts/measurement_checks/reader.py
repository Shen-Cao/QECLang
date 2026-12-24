"""One signed two-block instrument, with independent exact amplitude replay."""

from fractions import Fraction
from hashlib import sha256
import re

from port_checks import reader as ports
from port_checks.contract import digest, envelope
from port_checks.reader import check
from qeclang.algebra import BinaryMatrix
from qeclang.algebra.binary import set_bits
from qeclang.codes import Pauli
from qeclang.constructions import steane
from qeclang.workflow.json_input import JSONLimits
from static_checks.contract import equal, fields, read, require, wire

from . import amplitudes, merge

CANDIDATE = "qeclang.logical_measurement.v1"
INSPECTION = "qeclang.logical_measurement.inspection.v1"
PORTS = "dad9cfe9746b9ca470055a67b8e3149373b6a6d9f87a83035e79714be9ee8e6b"
INPUT = JSONLimits(250_000, 30_000, 24, 512, 64)
OUTPUT = JSONLimits(500_000, 60_000, 24, 512, 64)
CASES = ("00", "01", "10", "11", "+0", "+1", "++", "+-", "-+", "i+", "j+")
MAX_WORK = 2_000_000
# Fixed source and gate lists only. Reserve even for probability-zero branches.
# 100k covers both signed replays, matrix and frame checks. Per input allow
# 256 full sparse passes (80 gates x 2, four 16-Pauli panels and 32 extra)
# plus 1024 product-state factors and scalar checks.
WORK = 100_000 + len(CASES) * (256 * amplitudes.LIMIT + 1024)


def _same(actual, expected, reason):
    equal(actual, expected, reason, "invalid_candidate")


def _rank(ops):
    return BinaryMatrix(tuple(p.x | (p.z << 14) for p in ops), 28).rank()


def _signed(op):
    return ports._describe(op, 14)


def _program(program, operations, logicals):
    """Admit a closed serial schedule. No candidate-controlled gate loops."""
    fields(
        program,
        "inputs zero outputs discard events cell latency available branches parity axes",
        "program",
    )
    _same(program["inputs"], [0, 7], "inputs")
    _same(program["zero"], [q for q in range(15) if q not in (0, 7)], "initialization")
    _same(program["outputs"], list(range(14)), "outputs")
    _same(program["discard"], [14], "discard")
    _same(program["cell"], "s", "cell")
    _, xb, za, zb = logicals
    encoder = operations["encode"]["gates"]
    phase = operations["S"]["gates"]
    parity = za * zb
    stages = [
        ("encode_a", encoder),
        ("encode_b", [[g, *(q + 7 for q in qs)] for g, *qs in encoder]),
        ("s_a", phase),
        ("parity", [["CX", q, 14] for q in set_bits(parity.z)]),
        ("read", [["MZ", 14]]),
    ]
    events = program["events"]
    require(type(events) is list and len(events) == len(stages), "stage_count")
    end = 0
    previous = []
    for row, (name, gates) in zip(events, stages, strict=True):
        require(type(row) is list and len(row) == 5, "stage")
        duration = sum({"CX": 2, "MZ": 3}.get(g[0], 1) for g in gates)
        _same(row[:4], [name, end, end + duration, previous], "schedule")
        _same(row[4], gates, name)
        end += duration
        previous = [name]
    _same(program["latency"], 2, "latency")
    available = end + program["latency"]
    _same(program["available"], available, "availability")
    branches = program["branches"]
    require(type(branches) is list and len(branches) == 2, "branch_count")
    for s, b in enumerate(branches):
        fields(b, "s eigenvalue frame start end after gates", "branch")
        _same(b["s"], s, "outcome")
        _same(b["eigenvalue"], (-1) ** s, "eigenvalue")
        _same(b["after"], previous, "dependency")
        require(type(b["start"]) is int, "time")
        check(b["start"] >= available, "early_feedback")
        gates = [["X", q] for q in set_bits(xb.x)] if s else []
        _same(b["gates"], gates, "feedforward")
        _same([b["start"], b["end"]], [available, available + len(gates)], "closure")
    data = [g for row in events[:3] for g in row[4]]
    return data, events[3][4], branches


def _instrument(program, stabilizers, logicals, couplings, branches):
    xa, xb, za, zb = logicals
    # Pull the meter back. Its remaining Z factor acts on a known +Z input.
    meter = Pauli(0, 1 << 14)
    pulled = ports._push(meter, reversed(couplings))
    p = pulled * meter
    check(p == za * zb and p * p == Pauli(0, 0), "meter_sign")
    _same(program["parity"], _signed(p)["label"], "observable")
    phase = program["events"][2][4]
    rotated = ports._push(xa, phase)
    check(rotated == Pauli(0, 0, 1) * xa * za, "phase_sign")
    x, z = rotated * xb, za
    y = Pauli(0, 0, 1) * x * z
    axes = (x, y, z)
    check(y == Pauli(0, 0, 2) * xa * xb, "remaining_y")
    _same(program["axes"], dict(zip("XYZ", (_signed(a)["label"] for a in axes))), "axes")
    check(all(a.commutes(g) for a in (p, *axes) for g in stabilizers), "centralizer")
    check(all(a.commutes(p) and a * a == Pauli(0, 0) for a in axes), "sector")
    check(not x.commutes(z) and _rank([*stabilizers, p, x, z]) == 15, "remaining_pair")
    initial_rank = _rank(stabilizers)
    rank = _rank([*stabilizers, p])
    check(rank == 13 and initial_rank == 12, "code_rank")
    corrections = []
    for b in branches:
        f = Pauli(sum(1 << q for _, q in b["gates"]), 0)
        _same(b["frame"], _signed(f)["label"], "frame")
        check(f == (xb if b["s"] else Pauli(0, 0)), "correction")
        signed = Pauli(0, 0, 2 * b["s"]) * p
        check(
            f * signed * f == p and all(f * a * f == a for a in (*stabilizers, *axes)),
            "closure_sign",
        )
        corrections.append(
            dict(
                outcome=b["s"],
                before=_signed(signed),
                after=_signed(f * signed * f),
                frame=_signed(f),
                ready=b["end"],
            )
        )
    return (
        p,
        axes,
        dict(
            meter_pullback=ports._describe(pulled, 15),
            parity=_signed(p),
            axes=list(map(_signed, axes)),
            stabilizers=list(map(_signed, stabilizers)),
            rank_before=initial_rank,
            rank_branch=rank,
            k_before=14 - initial_rank,
            k_branch=14 - rank,
            corrections=corrections,
        ),
    )


def _bare(op, name):
    """Exact product-state moment in the bare input (all other sites are zero)."""
    label = _signed(op)["label"]
    value = 1 if label[0] == "+" else -1
    for q, axis in enumerate(label[1:]):
        if axis == "I":
            continue
        state = name[q // 7] if q in (0, 7) else "0"
        value *= {"Z": {"0": 1, "1": -1}, "X": {"+": 1, "-": -1}, "Y": {"i": 1, "j": -1}}[axis].get(
            state, 0
        )
    return value


def _project(name, moments, stabilizers, p, axes):
    """For commuting A use (<A> + sign <PA>) / (1 + sign <P>)."""
    mean, *pairs = (_bare(op, name) for op in moments)
    rows = []
    for s in (0, 1):
        sign = (-1) ** s
        mass = 1 + sign * mean
        prob = Fraction(mass, 2)
        before = after = None
        if mass:
            xyz = [
                Fraction(a + sign * b, mass) for a, b in zip(pairs[::2], pairs[1::2], strict=True)
            ]
            check(
                sum(v * v for v in xyz) == 1 and all(v.denominator == 1 for v in xyz),
                "branch_purity",
            )
            values = list(map(int, xyz))
            axis = next(op for op, v in zip(axes, values, strict=True) if v)
            check(_rank([*stabilizers, p, axis]) == 14, "state_rank")
            before = [sign, *values]
            after = [1, *values]
        rows.append(
            dict(s=s, probability=[prob.numerator, prob.denominator], before=before, after=after)
        )
    check(sum(Fraction(*r["probability"]) for r in rows) == 1, "completeness")
    return rows


def _truth(data, couplings, branches, stabilizers, p, axes):
    inverse = [[{"S": "S_DAG", "S_DAG": "S"}.get(g, g), *qs] for g, *qs in reversed(data)]
    observables = [p]
    for axis in axes:
        observables.extend((axis, p * axis))
    moments = [ports._push(op, inverse) for op in observables]
    truth = []
    for name in CASES:
        expected = _project(name, moments, stabilizers, p, axes)
        actual = amplitudes.cross_check(name, data, couplings, branches, stabilizers, p, axes)
        _same(actual, expected, "projection_mismatch")
        truth.append(dict(input=name, branches=actual))
    return truth


def certify(raw, pin, *, max_work=MAX_WORK):
    require(type(max_work) is int and 0 <= max_work <= MAX_WORK, "limit")
    require(type(pin) is str and re.fullmatch("[0-9a-f]{64}", pin), "pin")
    obj = read(raw, INPUT)
    require(sha256(raw).hexdigest() == pin, "binding")
    fields(obj, "schema body sha256", "envelope")
    require(obj["schema"] == CANDIDATE, "schema", "unsupported")
    b = obj["body"]
    require(obj["sha256"] == digest(dict(schema=CANDIDATE, body=b)), "digest")
    fields(b, "ports ssip program truth", "body")
    require(max_work >= WORK, "work", "budget_exhausted")

    # Pin the entire original input, including the ordered frame, before
    # recomputing its signed images. No imported inspection is admissible.
    raw_ports = wire(b["ports"])
    require(sha256(raw_ports).hexdigest() == PORTS, "port_source")
    proof = read(ports.certify(raw_ports, PORTS, max_gates=139), ports.OUTPUT)["body"]
    source = b["ports"]["body"]
    code = steane()
    frame = ports._frame(code, source["frame"])
    stabilizers, logicals = ports._block(code, frame, 2)
    structure = merge.verify(b["ssip"], stabilizers, logicals)
    program = b["program"]
    data, couplings, branches = _program(program, source["operations"], logicals)
    p, axes, instrument = _instrument(program, stabilizers, logicals, couplings, branches)
    _same(list(set_bits(p.z)), structure["frame_joint"], "merge_observable")
    truth = _truth(data, couplings, branches, stabilizers, p, axes)
    _same(b["truth"], truth, "truth_table")
    return envelope(
        INSPECTION,
        dict(
            status="checked",
            scope="ideal_steane_joint_z",
            candidate=pin,
            work=WORK,
            ports=PORTS,
            frame=proof["frame_sha256"],
            operations={key: proof["operations"][key] for key in ("encode", "S")},
            merge=structure,
            program=program,
            instrument=instrument,
            truth=truth,
            branch_check=dict(
                methods=["signed_projection", "integer_amplitudes"],
                conditional_data_rank=14,
                meter_factor="|s>",
                zero_probability="no_state",
            ),
        ),
    )


def inspect(raw, pin, inspection, *, max_work=MAX_WORK):
    read(inspection, OUTPUT)
    expected = certify(raw, pin, max_work=max_work)
    check(inspection == expected, "inspection_mismatch")
    return dict(status="checked", candidate=pin, inspection=sha256(expected).hexdigest())
