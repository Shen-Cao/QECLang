"""Fixed logical interfaces. No gate synthesis or verification here."""

from hashlib import sha256

from qeclang.workflow.json_input import JSONLimits
from static_checks.contract import wire

CANDIDATE = "qeclang.logical_ports.v1"
INSPECTION = "qeclang.logical_ports.inspection.v1"
INPUT = JSONLimits(100_000, 12_000, 20, 256, 64)
OUTPUT = JSONLimits(500_000, 60_000, 20, 256, 64)
GATE_LIMIT = 1024
SEQUENCE = ("H", "S", "CX", "H")
DURATIONS = {"H": 1, "S": 1, "S_DAG": 1, "CX": 2}
SOURCES = {
    "encode": "qldpc.circuits.get_encoding_circuit(only_zero=False)",
    "H": "transversal H on block 0",
    "S": "qldpc.circuits.get_transversal_s(validate=True)",
    "CX": "bitwise control block 0 to target block 1",
}


def digest(data):
    return sha256(wire(data)).hexdigest()


def envelope(schema, body):
    record = dict(schema=schema, body=body)
    return wire({**record, "sha256": digest(record)})


def ports(blocks, frame, encoding):
    encoded = [
        dict(logical=j, sites=list(range(7 * j, 7 * j + 7)), frame=frame) for j in range(blocks)
    ]
    bare = [dict(logical=j, sites=[7 * j], frame=None) for j in range(blocks)]
    return dict(
        inputs=bare if encoding else encoded,
        zero_inputs=[q for q in range(7 * blocks) if q % 7] if encoding else [],
        outputs=encoded,
        released=[],
    )


def provenance():
    return dict(
        qldpc="0.5.0",
        stim="1.16.0",
        methods=SOURCES,
        command="scripts/logical_ports.py export --external",
    )
