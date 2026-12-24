"""Offline admission, signed port checks and one separate classical timing probe."""

from hashlib import sha256
import re

from qeclang.algebra import BinaryMatrix
from qeclang.algebra.binary import set_bits
from qeclang.analysis.frame_io import import_logical_frame
from qeclang.analysis.logicals import css_logicals
from qeclang.codes import Pauli, SparseCSSCode
from qeclang.constructions import steane
from qeclang.io import to_dict
from static_checks.contract import Rejection, equal, fields, read, require

from .contract import (
    CANDIDATE,
    INSPECTION,
    INPUT,
    OUTPUT,
    DURATIONS,
    GATE_LIMIT,
    SEQUENCE,
    digest,
    envelope,
    ports,
    provenance,
)

# The requested logical operations, independent of any physical gate table.
GOALS = {
    "encode": ("X", "Z"),
    "H": ("Z", "X"),
    "S": ("Y", "Z"),
    "CX": ("XX", "IX", "ZI", "ZZ"),
}


def check(ok, reason):
    require(ok, reason, "invalid_candidate")


def _push(pauli, gates):
    """U P U† in i^p X^x Z^z order. CX preserves this order."""
    x, z, p = pauli.x, pauli.z, pauli.phase
    for name, q, *other in gates:
        bit = 1 << q
        if name == "H":
            if x & z & bit:
                p += 2
            if (x ^ z) & bit:
                x ^= bit
                z ^= bit
        elif name in ("S", "S_DAG"):
            if x & bit:
                p += 1 if name == "S" else -1
                z ^= bit
        elif name == "CX":
            t = 1 << other[0]
            if x & bit:
                x ^= t
            if z & t:
                z ^= bit
        else:
            raise ValueError("unadmitted operation")
    return Pauli(x, z, p)


def _describe(op, width):
    check(op.is_hermitian, "phase")
    sign = "-" if (op.phase - (op.x & op.z).bit_count()) % 4 else "+"
    label = "".join("IXZY"[(op.x >> i & 1) + 2 * (op.z >> i & 1)] for i in range(width))
    return dict(x=op.x, z=op.z, phase=op.phase, label=sign + label)


def _packed(op, width):
    return op.x | (op.z << width)


def _product(bits, generators):
    out = Pauli(0, 0)
    for i in set_bits(bits):
        out = out * generators[i]
    return out


def substitute(op, images):
    """Substitute images of X_0,...,X_k-1,Z_0,...,Z_k-1, retaining the phase."""
    return Pauli(0, 0, op.phase) * _product(_packed(op, len(images) // 2), images)


def _coordinates(generators, width):
    # Track coefficients while eliminating the binary vectors. Resolve the
    # missing phase separately by multiplying the original signed operators.
    pivots = {}

    def reduce(row, mask):
        while row and (i := row.bit_length() - 1) in pivots:
            basis, coeff = pivots[i]
            row ^= basis
            mask ^= coeff
        return row, mask

    for i, g in enumerate(generators):
        row, mask = reduce(_packed(g, width), 1 << i)
        check(row, "dependent_generators")
        pivots[row.bit_length() - 1] = row, mask

    def solve(op):
        row, mask = reduce(_packed(op, width), 0)
        check(not row, "outside_normalizer")
        return mask

    return solve


def _block(code, frame, k):
    # Stabilizers are block-major, X rows before Z. Logical axes are sector-major.
    stabilizers = []
    for j in range(k):
        stabilizers.extend(Pauli(r << (7 * j), 0) for r in code.hx.rows)
        stabilizers.extend(Pauli(0, r << (7 * j)) for r in code.hz.rows)
    x, z = (sum(1 << q for q in rows.rows[0]) for rows in (frame.x_logicals, frame.z_logicals))
    logicals = [Pauli(x << (7 * j), 0) for j in range(k)] + [
        Pauli(0, z << (7 * j)) for j in range(k)
    ]
    return stabilizers, logicals


def verify(code, frame, k, gates, expected, *, encoding):
    """Check stabilizer equality and the exact signed action on all logical axes."""
    n = 7 * k
    stabs, reps = _block(code, frame, k)
    solve = _coordinates(stabs + reps, n)
    m = len(stabs)
    inputs, axes = stabs, reps
    if encoding:
        inputs = [Pauli(0, 1 << q) for q in range(n) if q % 7]
        axes = [Pauli(1 << (7 * j), 0) for j in range(k)] + [
            Pauli(0, 1 << (7 * j)) for j in range(k)
        ]
    constraints = []
    images = []
    for src in inputs:
        image = _push(src, gates)
        coeff = solve(image)
        check(coeff >> m == 0, "stabilizer_space")
        check(image == _product(coeff, stabs), "stabilizer_sign")
        images.append(_packed(image, n))
        constraints.append(
            dict(
                input=_describe(src, n),
                image=_describe(image, n),
                stabilizers=list(set_bits(coeff)),
            )
        )
    rank = BinaryMatrix(tuple(images), 2 * n).rank()
    check(rank == m == n - k, "stabilizer_rank")

    logical = []
    action = []
    for src, want in zip(axes, expected, strict=True):
        image = _push(src, gates)
        coeff = solve(image)
        residual = coeff & ((1 << m) - 1)
        vector = coeff >> m
        check(vector == _packed(want, k), "logical_action")
        product = _product(residual, stabs)
        bare = product * _product(vector, reps)
        got = Pauli(vector & ((1 << k) - 1), vector >> k, image.phase - bare.phase)
        check(got == want, "logical_sign")
        check(image == product * substitute(got, reps), "representative")
        action.append(got)
        logical.append(
            dict(
                input=_describe(src, n),
                image=_describe(image, n),
                stabilizers=list(set_bits(residual)),
                logical=_describe(got, k),
            )
        )
    for i, a in enumerate(action):
        for j, b in enumerate(action):
            check(a.commutes(b) == (abs(i - j) != k), "symplectic")
    matrix = [[(_packed(op, k) >> j) & 1 for j in range(2 * k)] for op in action]
    return dict(
        n=n,
        k=k,
        rank=rank,
        stabilizer_images=constraints,
        logical_images=logical,
        symplectic_rows=matrix,
    ), action


def _frame(code, raw):
    try:
        frame = import_logical_frame(
            SparseCSSCode.from_packed(code),
            raw,
            max_bits=4096,
            max_work=4096,
            max_axis=7,
            max_nonzeros=64,
        )
    except (TypeError, ValueError) as exc:
        raise Rejection("frame") from exc
    chosen = css_logicals(code)
    for axis in "xz":
        equal(raw[axis + "_logicals"], [list(set_bits(getattr(chosen, axis)[0]))], "frame_order")
    return frame


def _feedback(spec):
    """One named measurement and a zero-duration dependency use, no conditional gate."""
    fields(spec, "latency events", "feedback")
    equal(spec["latency"], 2, "latency")
    rows = spec["events"]
    require(type(rows) is list and len(rows) == 5, "timing_count")
    steps = (
        ("reset", "R", [1], 1),
        ("first", "CX", [0, 1], 2),
        ("second", "CX", [2, 1], 2),
        ("result", "M", [1], 3),
        ("consume", "READ", [0], 0),
    )
    previous = []
    end = 0
    for event, (name, gate, sites, duration) in zip(rows, steps, strict=True):
        require(type(event) is list and len(event) == 6, "timing_event")
        tag, operation, targets, start, stop, inputs = event
        equal([tag, operation, targets], [name, gate, sites], "timing_port")
        equal(inputs, previous, "dependency")
        require(all(type(t) is int and 0 <= t <= 64 for t in (start, stop)), "time")
        check(stop - start == duration, "duration")
        if gate == "READ":
            available = end + spec["latency"]
            check(start >= available, "early_feedback")
            return dict(
                events=rows,
                measurement="result",
                site=1,
                cell=0,
                end=end,
                latency=spec["latency"],
                available=available,
                use=start,
                scope="timing_only",
            )
        check(start == end, "timing_order")
        end = stop
        previous = [name]


def _admit(ops, frame_hash, limit):
    fields(ops, " ".join(GOALS), "operations")
    tables = {}
    for name in GOALS:
        entry = ops[name]
        fields(entry, "ports gates gate_sha256", "operation")
        k = 2 if name == "CX" else 1
        equal(entry["ports"], ports(k, frame_hash, name == "encode"), "ports", "invalid_candidate")
        gates = entry["gates"]
        require(type(gates) is list and gates, "gates")
        require(len(gates) <= 128, "table_limit", "budget_exhausted")
        require(digest(gates) == entry["gate_sha256"], "gate_digest")
        for gate in gates:
            require(type(gate) is list and gate and type(gate[0]) is str, "instruction")
            op, *sites = gate
            require(op in DURATIONS, "nonunitary_or_unknown", "unsupported")
            require(len(sites) == (2 if op == "CX" else 1), "arity")
            require(all(type(s) is int and 0 <= s < 7 * k for s in sites), "site")
            check(len(set(sites)) == len(sites), "duplicate_site")
        tables[name] = gates
    work = (
        sum(map(len, tables.values()))
        + 2 * len(tables["encode"])
        + sum(len(tables[n]) for n in SEQUENCE)
    )
    require(work <= limit, "gate_budget", "budget_exhausted")
    return tables, work


def _stage(name, gates, interface, start=0, after=None):
    length = sum(DURATIONS[g[0]] for g in gates)
    return dict(
        name=name,
        ports=interface,
        start=start,
        end=start + length,
        depends_on=[] if after is None else [after],
        gate_count=len(gates),
        gate_sha256=digest(gates),
    )


def _compose(code, frame, frame_hash, tables, actions, proofs):
    # Two independent encoders, then the same verified interfaces in series.
    first = tables["encode"]
    gates = first + [[g, *(s + 7 for s in sites)] for g, *sites in first]
    stages = [_stage("encode_pair", gates, ports(2, frame_hash, True))]
    axes = [Pauli.from_label(s) for s in ("XI", "IX", "ZI", "IZ")]
    action = axes
    for index, name in enumerate(SEQUENCE):
        incoming = stages[-1]["ports"]["outputs"]
        interface = proofs[name]["ports"]
        if name != "CX":
            # Carry the untouched port, including its frame and placement.
            interface = dict(
                interface,
                inputs=interface["inputs"] + incoming[1:],
                outputs=interface["outputs"] + incoming[1:],
            )
        equal(incoming, interface["inputs"], "port_link")
        stages.append(_stage(name, tables[name], interface, stages[-1]["end"], index))
        gates.extend(tables[name])
        images = actions[name]
        if name != "CX":
            # H and S touch port zero. The other encoded block passes through.
            images = [images[0], axes[1], images[1], axes[3]]
        action = [substitute(p, images) for p in action]
    # Recheck the concatenated physical action starting from both bare inputs.
    proof, _ = verify(code, frame, 2, gates, action, encoding=True)
    return dict(stages=stages, gate_sha256=digest(gates), end=stages[-1]["end"], **proof)


def certify(candidate, pin, *, max_gates=GATE_LIMIT):
    """Issue one complete inspection or no mathematical statements."""
    require(type(max_gates) is int and 0 <= max_gates <= GATE_LIMIT, "limit")
    require(type(pin) is str and re.fullmatch("[0-9a-f]{64}", pin), "pin")
    obj = read(candidate, INPUT)
    require(sha256(candidate).hexdigest() == pin, "binding")
    fields(obj, "schema body sha256", "envelope")
    require(obj["schema"] == CANDIDATE, "schema", "unsupported")
    b = obj["body"]
    require(obj["sha256"] == digest(dict(schema=CANDIDATE, body=b)), "digest")
    fields(b, "code frame reported operations sequence feedback", "body")
    code = steane()
    equal(b["code"], to_dict(code), "code")
    equal(b["reported"], provenance(), "origin", "unsupported")
    equal(b["sequence"], list(SEQUENCE), "sequence", "unsupported")
    frame_hash = digest(b["frame"])
    tables, work = _admit(b["operations"], frame_hash, max_gates)
    timing = _feedback(b["feedback"])
    frame = _frame(code, b["frame"])
    proofs, actions = {}, {}
    for name, labels in GOALS.items():
        expected = [Pauli.from_label(s) for s in labels]
        proof, actions[name] = verify(
            code, frame, len(labels) // 2, tables[name], expected, encoding=name == "encode"
        )
        proofs[name] = dict(**_stage(name, tables[name], b["operations"][name]["ports"]), **proof)
    sequence = _compose(code, frame, frame_hash, tables, actions, proofs)
    return envelope(
        INSPECTION,
        dict(
            status="checked",
            scope="ideal_isometry_up_to_global_phase",
            candidate=pin,
            code_sha256=digest(b["code"]),
            frame_sha256=frame_hash,
            reported=b["reported"],
            gate_slots=DURATIONS,
            gate_visits=work,
            operations=proofs,
            composition=sequence,
            feedback=timing,
        ),
    )


def inspect(candidate, pin, inspection, *, max_gates=GATE_LIMIT):
    read(inspection, OUTPUT)
    expected = certify(candidate, pin, max_gates=max_gates)
    check(inspection == expected, "inspection_mismatch")
    return dict(status="checked", candidate=pin, inspection=sha256(expected).hexdigest())
