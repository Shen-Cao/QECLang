"""Fixed design and bounded wire format. No sampling or statistical code."""

from hashlib import sha256
from pathlib import Path

from qeclang.workflow.json_input import JSONLimits, canonical_json, loads_json

DESIGN = "8cfc4bfeb4a3957f487d1e69f8a23c01e16251d6cb660a6a05312fc23b9c8929"
STAGES = ("history", "holdout", "pilot", "confirm")
SCHEMA = "qeclang.memory.trials.v1"
INDEX = JSONLimits(262144, 50000, 16, 1024, 128)
ROW = JSONLimits(32768, 8192, 8, 8192, 512)
LABELS = "DRILS"
WIDTH = {"bb": 12, "mixed": 12, "a2": 28, "target": 30}


def require(ok, why):
    if not ok:
        raise ValueError(why)


def wire(value):
    return canonical_json(value).encode("ascii")


def digest(data):
    return sha256(data).hexdigest()


def bounded(path, cap):
    with path.open("rb") as stream:
        data = stream.read(cap + 1)
    require(len(data) <= cap, "byte limit")
    return data


def parse(raw, limits=INDEX):
    value = loads_json(raw, limits=limits)
    require(wire(value) == raw, "noncanonical")
    return value


def design():
    plan = loads_json(
        bounded(Path(__file__).with_name("design.json"), INDEX.max_bytes), limits=INDEX
    )
    require(digest(wire(plan)) == DESIGN, "changed registration")
    return plan
