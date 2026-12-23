"""Closed synthetic profiles and checked inputs for a sequential layout exchange."""

from dataclasses import dataclass
from hashlib import sha256
import json

from memory_checks import packet, reader
from qeclang.workflow.json_input import JSONLimitExceeded, JSONLimits, canonical_json, loads_json

PROFILE = "qeclang.static.profile.v1"
PROGRAM = "qeclang.static.program.v1"
VERDICT = "qeclang.static.inspection.v1"
LIMIT = 130_000
SECONDS = 60
PROFILE_LIMITS = JSONLimits(100_000, 10_000, 10, 256, 32)
PROGRAM_LIMITS = JSONLimits(8_000_000, 1_000_000, 14, 256, 64)
SEEDS = (31, 37, 41, 43)


class Rejection(ValueError):
    """Public diagnostic made only of static labels."""

    def __init__(self, reason, status="malformed"):
        super().__init__(reason)
        self.status = status
        self.reason = reason


def require(condition, reason, status="malformed"):
    if not condition:
        raise Rejection(reason, status)


def fields(obj, names, reason):
    require(type(obj) is dict and set(obj) == set(names.split()), reason)


def wire(obj):
    return canonical_json(obj).encode("ascii")


def equal(a, b, reason, status="malformed"):
    # Numeric comparisons in Python otherwise conflate true, 1 and 1.0.
    require(wire(a) == wire(b), reason, status)


def read(raw, limits):
    require(type(raw) is bytes, "immutable_input")
    try:
        obj = loads_json(raw, limits=limits)
    except JSONLimitExceeded as exc:
        raise Rejection("json_limit", "budget_exhausted") from exc
    except ValueError as exc:
        raise Rejection("invalid_json") from exc
    require(wire(obj) == raw, "noncanonical")
    return obj


def _resource(value, unit, coverage="modeled"):
    return dict(
        value=value,
        unit=unit,
        source="synthetic-assumption-v1",
        coverage=coverage,
        required=coverage == "modeled",
    )


def profile(name):
    """Two normative assignments. No device defaults or user-supplied extensions."""
    require(name in ("grid16", "line3"), "profile_id", "unsupported")
    grid = name == "grid16"
    sites = list(range(256 if grid else 3))
    singles = sites if grid else [1]
    edges = [[0, 1], [2, 1]]
    if grid:
        edges = [
            [s, t]
            for s in sites
            for t in sites
            if abs(s // 16 - t // 16) + abs(s % 16 - t % 16) == 1
        ]
    resources = dict(
        sites=_resource(sites, "site-id"),
        data_sites=_resource(sites if grid else [0, 2], "site-id"),
        ancilla_sites=_resource(singles, "site-id"),
        bad_sites=_resource([], "site-id"),
        local_dimension=_resource(2, "levels"),
        capacity=_resource(1, "qubit/site"),
        native=_resource(dict(R=1, H=1, CX=2, M=3), "slot"),
        single_site_targets=_resource({gate: singles for gate in ("H", "R", "M")}, "site-id"),
        directed_cx=_resource(edges, "control-target"),
        resources=_resource(dict(R="drive", H="drive", CX="drive", M="readout"), "channel"),
        exclusive_groups=_resource([["drive", "readout"]], "channel"),
        schedule=_resource("serial-ready-barrier", "policy"),
        measurement_latency=_resource(2, "slot"),
        motion=_resource("none", "policy"),
        transport=_resource(None, "slot", "unsupported"),
        noise_ref=_resource("ideal", "model"),
        omitted=_resource(
            ["idle_noise", "leakage", "loss", "crosstalk", "calibration"], "effect", "omitted"
        ),
    )
    return dict(schema=PROFILE, id=name, origin="synthetic", resources=resources)


def load_profile(raw):
    data = read(raw, PROFILE_LIMITS)
    fields(data, "schema id origin resources", "profile_fields")
    require(data["schema"] == PROFILE, "profile_version", "unsupported")
    expected = profile(data["id"])
    require(data["origin"] == expected["origin"], "profile_origin")
    rows = data["resources"]
    require(type(rows) is dict, "resources")
    require(not rows.keys() - expected["resources"].keys(), "extra_resource", "unsupported")
    values = {}
    for key, spec in expected["resources"].items():
        require(key in rows, "missing_" + key)
        row = rows[key]
        fields(row, "unit source required coverage value", "fields_" + key)
        require(type(row["required"]) is bool, "required_" + key)
        require(row["coverage"] in ("modeled", "omitted", "unsupported"), "coverage_" + key)
        require(
            not row["required"] or row["coverage"] == "modeled", "unmodeled_" + key, "unsupported"
        )
        require(row["unit"] == spec["unit"], "unit_" + key, "unsupported")
        equal(row, spec, "profile_" + key, "unsupported")
        values[key] = row["value"]
    return data["id"], values


@dataclass(frozen=True)
class Task:
    request: dict
    resources: dict
    ir: dict
    checks: dict


def bind(code, basis, seed, profile_bytes, e4):
    """Bind fresh private data to the caller's input, never to candidate-selected bytes."""
    name, resources = load_profile(profile_bytes)
    line = code == "zz"
    require(type(code) is str and code in ("zz", *packet.CASES), "code", "unsupported")
    require(type(seed) is int and seed in ((0,) if line else SEEDS), "seed")
    require(type(basis) is str and basis in (("z",) if line else ("x", "z")), "basis")
    require(name == ("line3" if line else "grid16"), "wrong_profile")
    pins = dict(
        code=code,
        basis=basis,
        rounds=1 if line else 3,
        seed=seed,
        schedule="S",
        profile=name,
        profile_sha256=sha256(profile_bytes).hexdigest(),
        max_events=LIMIT,
        compiler_limit_seconds=SECONDS,
    )
    if line:
        require(e4 is None, "unexpected_source")
        ir = dict(
            n_data=2,
            n_qubits=3,
            detectors=[],
            observables=[],
            operations=[
                dict(name=g, targets=q, probability=None)
                for g, q in [("R", [2]), ("CX", [0, 2]), ("CX", [1, 2]), ("M", [2]), ("TICK", [])]
            ],
        )
        checks = dict(x=[], z=[[0, 1]])
        pins.update(source="Z0-Z2-parity-v1", logical_frame=None, e4=None)
    else:
        require(type(e4) is bytes, "missing_source")
        try:
            verified = reader.inspect(e4, code, basis, 3)
        except JSONLimitExceeded as exc:
            raise Rejection("source_limit", "budget_exhausted") from exc
        except (ValueError, TypeError, KeyError, IndexError, ArithmeticError) as exc:
            raise Rejection("invalid_source") from exc
        body = json.loads(e4)["body"]
        ir = body["ir"]
        source = body["source"]
        if code in packet.MANIFESTS:
            checks = source["body"]["checks"]
        else:
            checks = {s: source["code"]["h" + s] for s in "xz"}
        pins.update(
            source=verified["source"],
            logical_frame=verified["logical_frame"],
            e4=sha256(e4).hexdigest(),
        )
    return Task(pins, resources, ir, checks)
