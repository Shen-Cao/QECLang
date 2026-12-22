"""Closed requests and wire limits for the sequential known-state examples."""

from hashlib import sha256
from pathlib import Path

from qeclang.constructions import steane, toric
from qeclang.workflow.json_input import JSONLimits, canonical_json
from rate_optimum.e2_record import SOURCE_LIMITS

SCHEMA = "qeclang.memory.e4.v1"
STIM = "1.16.0"
BUDGET = 50_000_000
STRICT = dict(
    decompose_errors=False,
    flatten_loops=False,
    allow_gauge_detectors=False,
    approximate_disjoint_errors=False,
)
LIMITS = JSONLimits(
    max_bytes=16_000_000,
    max_payload_items=600_000,
    max_payload_depth=24,
    max_string_length=10_000_000,
    max_integer_bits=128,
)
MANIFESTS = {"target": "cyclic_126_30_10.json", "a2": "generalized_bicycle_a2.json"}
CASES = ("steane", "toric2", *MANIFESTS)
CHANNELS = (
    "data_depolarization",
    "reset_flip",
    "one_qubit_depolarization",
    "two_qubit_depolarization",
    "measurement_flip",
)


class StimVersionMismatch(ValueError):
    """The imported backend does not match the fixed experiment version."""


class ConversionFailure(ValueError):
    """Execution failed after admitting the input and loading the backend."""


def request(case, basis, rounds, no_storage=False):
    if case not in CASES or basis not in ("x", "z"):
        raise ValueError("unsupported case or basis")
    if type(rounds) is not int or rounds not in ((1, 3, 5) if case in MANIFESTS else (1, 3)):
        raise ValueError("unsupported round count")
    if type(no_storage) is not bool or (no_storage and (case, basis, rounds) != ("steane", "z", 1)):
        raise ValueError("unsupported noise control")
    rates = dict.fromkeys(CHANNELS, 0.001)
    if no_storage:
        rates["data_depolarization"] = 0.0
    return dict(case=case, basis=basis, rounds=rounds, noise=rates)


def manifest(case):
    root = Path(__file__).resolve().parents[2]
    with (root / "examples" / "constructions" / MANIFESTS[case]).open("rb") as stream:
        return stream.read(SOURCE_LIMITS.max_bytes + 1)


def small(case):
    return steane() if case == "steane" else toric(2)


def digest(obj):
    return sha256(canonical_json(obj).encode("ascii")).hexdigest()


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def equal(actual, expected, reason):
    require(canonical_json(actual) == canonical_json(expected), reason)


def fields(obj, names, reason):
    require(type(obj) is dict and set(obj) == set(names.split()), reason)
