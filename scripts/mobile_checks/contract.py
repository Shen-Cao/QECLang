"""Two cost assignments on one zoned neutral-atom scenario, plus a one-round grid control."""

from hashlib import sha256
import json

from memory_checks import packet, reader
from qeclang.workflow.json_input import JSONLimitExceeded, JSONLimits
from static_checks import contract as static
from static_checks.contract import Rejection, Task, equal, fields, read, require

PROFILE = "qeclang.zoned.profile.v1"
PROGRAM = "qeclang.zoned.program.v1"
VERDICT = "qeclang.zoned.inspection.v1"
RATIOS = {"aod1": 1, "aod10": 10}
GRID = "grid16"
CASES = ("steane", "target", "a2")
EVENTS = 30_000
SOURCES = {
    "B": dict(
        url="https://eapg.mit.edu/wp-content/uploads/2024/12/Logical_Quantum_Processor_Bluvstein_Nature.pdf#page=9",
        location="Methods, Programming circuits: Zone parameter choices, Shuttling and transfers",
    ),
    "L": dict(url="https://arxiv.org/html/2411.11784v1", location="Section III, Figs. 2-3"),
}


def _item(value, unit, source="scenario", coverage="modeled"):
    return dict(
        value=value, unit=unit, source=source, required=coverage == "modeled", coverage=coverage
    )


def profile(name):
    require(type(name) is str and name in RATIOS, "platform", "unsupported")
    storage = list(range(256))
    coords = [[3 * (i % 16), 3 * (i // 16)] for i in storage]
    coords.extend([[21, 60], [23, 60], [33, 60], [35, 60], [21, -15]])
    resources = dict(
        local_dimension=_item(2, "levels"),
        sites=_item(coords, "um"),
        zones=_item(
            dict(storage=storage, entangling=[256, 257, 258, 259], readout=[260]), "site-id"
        ),
        capacity=_item(1, "atom/trap"),
        storage_pitch=_item(3, "um", "L"),
        gate_pairs=_item([[256, 257], [258, 259]], "site-id"),
        pair_max=_item(2, "um", "B"),
        spectator_min=_item(10, "um", "B"),
        zone_min=_item(10, "um", "L"),
        targets=_item(dict(R="storage", H="storage", M="readout", CX="ordered-pair"), "policy"),
        cx=_item("H(target) CZ H(target)", "macro"),
        transport=_item("SLM-AOD-SLM", "handoff", "B"),
        aod_axes=_item([1, 1], "active-row-column-count"),
        paths=_item("home-work-home", "arc-policy"),
        corridor_y=_item(dict(entangling=54, readout=-9), "um"),
        track_x=_item([0, 46], "um-range"),
        clearance=_item(1, "um"),
        flight_unit=_item(12, "um"),
        flight_ratio=_item(RATIOS[name], "CX/started-unit-per-leg"),
        native=_item(dict(R=1, H=1, CX=2, M=3, transfer=1), "slot"),
        measurement_latency=_item(2, "slot"),
        schedule=_item("serial-return-barrier", "policy"),
        locks=_item(
            dict(
                MOVE=["transfer", "aod-x", "aod-y", "lane"],
                R=["reset"],
                H=["raman"],
                CX=["raman", "rydberg"],
                M=["imaging"],
            ),
            "exclusive-resource",
        ),
        measurement=_item("atom-retaining", "policy"),
        noise_ref=_item("ideal-lossless", "model"),
        omitted=_item(
            [
                "calibration",
                "trap_errors",
                "idle_noise",
                "heating",
                "recooling",
                "crosstalk",
                "leakage",
                "atom_loss",
                "loss_notification",
                "beam_retarget_time",
            ],
            "effect",
            coverage="omitted",
        ),
        unsupported=_item(
            ["refill", "feedback", "parallel_pulses", "multi_tone", "dynamic_erasure"],
            "capability",
            coverage="unsupported",
        ),
    )
    return dict(
        schema=PROFILE,
        id=name,
        sources={k: v.copy() for k, v in SOURCES.items()},
        resources=resources,
    )


def _load(name, raw):
    if name == GRID:
        ident, values = static.load_profile(raw)
        require(ident == GRID, "profile_binding")
        return values
    data = read(raw, static.PROFILE_LIMITS)
    fields(data, "schema id sources resources", "profile_fields")
    require(data["schema"] == PROFILE, "profile_version", "unsupported")
    require(data["id"] == name, "profile_binding")
    spec = profile(name)
    equal(data["sources"], spec["sources"], "sources")
    rows = data["resources"]
    require(type(rows) is dict, "resources")
    require(not rows.keys() - spec["resources"].keys(), "extra_resource", "unsupported")
    values = {}
    for key, expected in spec["resources"].items():
        require(key in rows, "missing_" + key)
        row = rows[key]
        fields(row, "value unit required coverage source", "resource_fields")
        require(type(row["required"]) is bool, "required")
        require(
            not row["required"] or row["coverage"] == "modeled", "unmodeled_" + key, "unsupported"
        )
        require(row["unit"] == expected["unit"], "unit_" + key, "unsupported")
        equal(row, expected, "resource_" + key, "unsupported")
        values[key] = row["value"]
    return values


# Same compact JSON, with room for explicit time intervals and resource lists.
LIMITS = JSONLimits(8_000_000, 1_000_000, 16, 256, 64)


def bind(name, code, basis, rounds, seed, raw, e4):
    """Caller pins the platform separately from both untrusted files."""
    require(type(name) is str and name in (GRID, *RATIOS), "platform", "unsupported")
    require(type(code) is str and code in CASES, "code", "unsupported")
    require(type(basis) is str and basis in ("x", "z"), "basis")
    require(type(seed) is int and seed in static.SEEDS, "seed")
    require(type(rounds) is int and rounds in (1, 3), "rounds")
    require(rounds == 3 or code == "steane", "case_rounds", "unsupported")
    require(name != GRID or rounds == 1, "use_static_driver", "unsupported")
    resources = _load(name, raw)
    require(type(e4) is bytes, "source")
    try:
        bound = reader.inspect(e4, code, basis, rounds)
    except JSONLimitExceeded as exc:
        raise Rejection("source_limit", "budget_exhausted") from exc
    except (ValueError, TypeError, IndexError, KeyError, ArithmeticError) as exc:
        raise Rejection("source") from exc
    body = json.loads(e4)["body"]
    source = body["source"]
    if code in packet.MANIFESTS:
        checks = source["body"]["checks"]
    else:
        checks = {s: source["code"]["h" + s] for s in "xz"}
    pins = dict(
        code=code,
        basis=basis,
        rounds=rounds,
        seed=seed,
        schedule="S",
        profile=name,
        profile_sha256=sha256(raw).hexdigest(),
        source=bound["source"],
        logical_frame=bound["logical_frame"],
        e4=sha256(e4).hexdigest(),
        compiler_limit_seconds=static.SECONDS,
        max_events=static.LIMIT if name == GRID else EVENTS,
    )
    return Task(pins, resources, body["ir"], checks)
