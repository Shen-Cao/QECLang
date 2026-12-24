"""Optional source capture. Run only in a separate SSIP 0.1.1 environment."""

from hashlib import sha256
from importlib.metadata import version
import json
from operator import index
import sys


def _bits(row):
    if any(bit not in (0, 1) for bit in row):
        raise ValueError("nonbinary source")
    return [int(bit) for bit in row]


def capture():
    if version("ssip") != "0.1.1":
        raise ValueError("expected ssip 0.1.1")
    from ssip.code_examples import Steane_code
    from ssip.pushouts import external_merge_by_indices

    result = external_merge_by_indices(
        Steane_code, Steane_code, [1, 4, 6], [1, 4, 6], basis="Z", depth=1, return_data=True
    )
    body = dict(
        producer="ssip",
        version=version("ssip"),
        command="python -IB scripts/measurement_checks/extract_ssip.py",
        imports=[
            "from ssip.code_examples import Steane_code",
            "from ssip.pushouts import external_merge_by_indices",
        ],
        call='external_merge_by_indices(Steane_code, Steane_code, [1,4,6], [1,4,6], basis="Z", depth=1, return_data=True)',
        PX=list(map(_bits, result.Code.PX)),
        PZ=list(map(_bits, result.Code.PZ)),
        MergeMap=list(map(_bits, result.MergeMap)),
    )
    for key in ("NewQubits", "NewZStabs", "NewXStabs"):
        body[key] = list(map(index, getattr(result, key)))
    for key in ("OldZLogicals", "OldXLogicals", "NewZLogicals", "NewXLogicals"):
        body[key] = [[i for i, bit in enumerate(_bits(row)) if bit] for row in getattr(result, key)]
    return body


if __name__ == "__main__":

    def wire(value):
        return json.dumps(value, sort_keys=True, separators=(",", ":")).encode("ascii")

    data = dict(schema="qeclang.ssip.steane.v1", body=capture())
    sys.stdout.buffer.write(wire({**data, "sha256": sha256(wire(data)).hexdigest()}))
