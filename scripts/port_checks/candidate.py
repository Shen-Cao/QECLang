"""Supply untrusted Steane gate lists, from a saved example or an optional live export."""

from importlib.metadata import version

from qeclang.analysis.frame_io import export_logical_frame
from qeclang.constructions import steane
from qeclang.io import to_dict
from static_checks.contract import require

from .contract import CANDIDATE, DURATIONS, SEQUENCE, digest, envelope, ports, provenance

# Grouped targets in the order returned by the two public calls in _external.
# Store only elementary circuit instructions, never a logical tableau.
ENCODER = (
    ("CX", 4, 0, 0, 4, 4, 0),
    ("H", 1),
    ("CX", 1, 0, 5, 1, 1, 5, 5, 1, 1, 4),
    ("H", 2),
    ("CX", 2, 1, 2, 4, 2, 5, 4, 2, 5, 2, 6, 2, 6, 3, 3, 6, 6, 3, 3, 4),
    ("H", 6),
    ("CX", 6, 3, 4, 5, 4, 6, 5, 4, 6, 4, 6, 5, 5, 6, 6, 5, 5, 6),
)
PHASE = (("S", 0, 2, 4, 6), ("S_DAG", 1, 3, 5))


def _external(code):
    for name in ("qldpc", "stim"):
        label = version(name)
        require(type(label) is str and label.strip(), "release", "backend_error")
        require(label == provenance()[name], "release", "version_mismatch")
    import qldpc
    import stim
    from qldpc import circuits, codes

    require(
        (qldpc.__version__, stim.__version__) == ("0.5.0", "1.16.0"), "module", "version_mismatch"
    )
    h = [[(row >> j) & 1 for j in range(7)] for row in code.hx.rows]
    css = codes.CSSCode(h, h)
    require(css.matrix_x.tolist() == css.matrix_z.tolist() == h, "physical_order")

    def copy(circuit):
        require(circuit.num_qubits == 7, "width")
        instructions = []
        for op in circuit:
            require(
                isinstance(op, stim.CircuitInstruction) and not op.gate_args_copy() and not op.tag,
                "instruction",
                "unsupported",
            )
            targets = op.targets_copy()
            require(
                all(t.is_qubit_target and not t.is_inverted_result_target for t in targets),
                "classical_target",
                "unsupported",
            )
            instructions.append((op.name, *(t.value for t in targets)))
        return instructions

    return copy(circuits.get_encoding_circuit(css, only_zero=False)), copy(
        circuits.get_transversal_s(css, validate=True)
    )


def _split(instructions):
    gates = []
    for name, *targets in instructions:
        require(name in DURATIONS, "gate", "unsupported")
        size = 2 if name == "CX" else 1
        require(targets and len(targets) % size == 0, "arity")
        for i in range(0, len(targets), size):
            gates.append([name, *targets[i : i + size]])
    return gates


def produce(*, external=False):
    code = steane()
    frame = export_logical_frame(code)
    encoder, phase = _external(code) if external else (ENCODER, PHASE)
    tables = {
        "encode": _split(encoder),
        "H": [["H", i] for i in range(7)],
        "S": _split(phase),
        "CX": [["CX", i, i + 7] for i in range(7)],
    }
    operations = {
        name: dict(
            gates=gates,
            gate_sha256=digest(gates),
            ports=ports(2 if name == "CX" else 1, digest(frame), name == "encode"),
        )
        for name, gates in tables.items()
    }
    timing = dict(
        latency=2,
        events=[
            ["reset", "R", [1], 0, 1, []],
            ["first", "CX", [0, 1], 1, 3, ["reset"]],
            ["second", "CX", [2, 1], 3, 5, ["first"]],
            ["result", "M", [1], 5, 8, ["second"]],
            ["consume", "READ", [0], 10, 10, ["result"]],
        ],
    )
    return envelope(
        CANDIDATE,
        dict(
            code=to_dict(code),
            frame=frame,
            reported=provenance(),
            operations=operations,
            sequence=list(SEQUENCE),
            feedback=timing,
        ),
    )
