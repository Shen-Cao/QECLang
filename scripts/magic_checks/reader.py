"""Fixed logical T request. Only the measured parent and the model are inputs."""

from hashlib import sha256
from math import gcd
import re

from measurement_checks import reader as measurement
from port_checks.contract import digest, envelope
from port_checks.reader import check
from static_checks.contract import fields, read, require, wire

from . import injection, ledger

CANDIDATE = "qeclang.magic_supply.v1"
INSPECTION = "qeclang.magic_supply.inspection.v1"
INPUT, OUTPUT = measurement.INPUT, measurement.OUTPUT
MAX_WORK = 2_000_000
# Reserve once, including impossible inputs and both failed attempts.
WORK = 832_160 + 100_000 + 22 * 4096 + 40 * 2048 + 4 * 1024
PINS = dict(
    measurement="6dce95f847422aea3d792290520dc1c99e4eec4c4f749f4e03990d711f355127",
    inspection="99aa4624cf2dd235119a891c2344678a4a4ed236ec2f8578ba0ff66645b4bf58",
    ports=measurement.PORTS,
    frame="9665400cf51dea50a8f0cebb990ce48df516349fd95b8fcad8579f24df796ddc",
    ssip="9b2d396776c06aea7c8c406406b95b8eca6b7a1cbf987f085cfb4bade02723be",
    phase_gates="09cfaee0609c8bd022d7d84a8fef1d3c1d45361a43a59b80c2187d545720822f",
)
REQUEST = dict(
    id="steane-zz-t-once-01",
    input="++",
    gate="T",
    count=1,
    deadline=168,
    min_on_time=[7, 8],
    primary="B",
)


def _admit(raw, limits, schema):
    obj = read(raw, limits)
    fields(obj, "schema body sha256", "envelope")
    require(type(obj["schema"]) is str, "schema")
    require(obj["schema"] == schema, "schema", "unsupported")
    require(obj["sha256"] == digest(dict(schema=schema, body=obj["body"])), "digest")
    return obj["body"]


def _match(actual, expected, reason):
    # Only the reader supplies patterns. Type and predicate leaves describe
    # structure. Concrete JSON leaves compare exact frozen or replayed values.
    if isinstance(expected, type):
        require(type(actual) is expected, reason)
        return
    if callable(expected):
        require(expected(actual), reason)
        return
    require(type(actual) is type(expected), reason)
    if type(expected) is dict:
        require(actual.keys() == expected.keys(), reason)
        for key, value in expected.items():
            _match(actual[key], value, reason)
    elif type(expected) is list:
        require(len(actual) == len(expected), reason)
        for a, b in zip(actual, expected, strict=True):
            _match(a, b, reason)
    else:
        check(actual == expected, reason)


def _reduced(width):
    def valid(parts):
        return (
            type(parts) is list
            and len(parts) == width
            and all(type(n) is int for n in parts)
            and parts[-1] > 0
            and gcd(*parts) == 1
        )

    return valid


_RATIO = _reduced(2)
_REAL = _reduced(3)
_COMPLEX = [_REAL, _REAL]
_MATRIX = [[_COMPLEX] * 2] * 2
_COUNTS = (
    "raw_in produced rejected consumed good_discarded recycled stock_end "
    "meter_discarded cx mz s s_dag"
).split()
_COSTS = (
    "factory_slots factory_position_slots wait_slots buffer_state_slots elapsed_slots "
    "data_site_slots data_busy_site_slots data_idle_site_slots data_wait_site_slots "
    "resource_site_slots"
).split()
_PAIRED = {"prepare", "herald", "enqueue", "issue", "CX", "MZ"}
_SINGLE = {"reject", "discard", "feedback_wait", "S", "S_DAG", "ready", "abort"}
_MAGIC_WIRE = [z.parts() for z in injection.MAGIC]
_MODEL, _CASES = ledger.model(), ledger.cases()


def _label(width):
    return lambda s: type(s) is str and re.fullmatch(rf"[+-][IXYZ]{{{width}}}", s)


def _hash(s):
    return type(s) is str and re.fullmatch("[0-9a-f]{64}", s)


def _row(row, **columns):
    fields(row, " ".join(columns), "columns")
    for name, form in columns.items():
        _match(row[name], form, name)


def _trace(row, slot):
    # The wire layout has five path variants in order S0, S1, FS0, FS1, FF.
    # Check arities only. Event identities, times and links need the replay.
    events = row["events"]
    require(type(events) is list, "events")
    require(len(events) <= 32, "events", "budget_exhausted")
    require(len(events) == (11, 18, 14, 21, 7)[slot], "events")
    for i, event in enumerate(events):
        require(type(event) is list and len(event) == 6, "events")
        kind = event[1]
        require(type(kind) is str and (kind in _PAIRED or kind in _SINGLE), "events")
        pair = kind in _PAIRED
        _match(
            event, [int, str, int, int, [str, str] if pair else [str], [int] if i else []], "events"
        )


def _tables(tables, parent, *, inspection=False):
    for name, n in (("ideal", 22), ("paths", 40), ("summary", 4)):
        require(type(tables[name]) is list and len(tables[name]) == n, name)

    # The pinned parent supplies the null mask only. Recompute every state
    # from the gates later, regardless of the claimed branch probabilities.
    branches = (b for record in parent["body"]["truth"] for b in record["branches"])
    outcome = dict(
        m=int,
        conditional=_RATIO,
        joint_given_supply=_RATIO,
        before_xyz=[_REAL] * 3,
        after_xyz=[_REAL] * 3,
        phase_gate_count=int,
    )
    for row, branch in zip(tables["ideal"], branches, strict=True):
        absent = branch["after"] is None
        _row(
            row,
            input=str,
            s=int,
            p_s=_RATIO,
            ready=None if absent else int,
            after=None if absent else [int] * 4,
            outcomes=None if absent else [outcome] * 2,
        )

    for i, row in enumerate(tables["paths"]):
        slot = i % 5
        nullable = None if slot == 4 else int
        extras = (
            dict(events=list, inventory=[[int] * 4] * (0 if slot == 4 else 2)) if inspection else {}
        )
        _row(
            row,
            case=str,
            s=int,
            path=str,
            mass=_RATIO,
            attempts=[[int, int, int, int, str]] * (1 if slot < 2 else 2),
            consume_at=nullable,
            measure_end=nullable,
            m_ready=nullable,
            m=nullable,
            ready_or_abort=int,
            status=str,
            data=str if slot == 4 else [str, int, int],
            counts=dict.fromkeys([*_COUNTS, "stock_peak"], int),
            costs=dict.fromkeys(_COSTS, int),
            **extras,
        )
        if inspection:
            _trace(row, slot)
    for row in tables["summary"]:
        extras = dict(on_time_by_s=[_RATIO] * 2) if inspection else {}
        _row(
            row,
            case=str,
            delivered=_RATIO,
            on_time=_RATIO,
            late=_RATIO,
            exhausted=_RATIO,
            miss=_RATIO,
            meets_target=bool,
            expected_counts=dict.fromkeys(_COUNTS, _RATIO),
            expected_costs=dict.fromkeys(_COSTS, _RATIO),
            peaks=dict(factory=int, data=int, buffer=int, resource=int),
            ready_quantiles=[int] * 3,
            **extras,
        )


def _parameters(request, cases):
    require(type(request) is dict and "min_on_time" in request, "request")
    _match(request["min_on_time"], _RATIO, "request")
    _match(request, REQUEST, "request")
    require(type(cases) is list and len(cases) == len(_CASES), "cases")
    for row in cases:
        require(type(row) is dict and type(row.get("yield")) is dict, "cases")
        _match(row["yield"].get("value"), _RATIO, "cases")
    _match(cases, _CASES, "cases")


def _inspection(body, parent):
    fields(
        body,
        "status scope candidate pins request work frame action ideal paths summary assumptions",
        "inspection",
    )
    require(
        type(body["status"]) is str
        and type(body["scope"]) is str
        and type(body["work"]) is int
        and _hash(body["candidate"]),
        "inspection",
    )
    _match(body["pins"], PINS, "pins")
    assumptions = body["assumptions"]
    fields(assumptions, "model cases source declared clock", "assumptions")
    _parameters(body["request"], assumptions["cases"])
    _match(
        assumptions,
        dict(model=_MODEL, cases=list, source=str, declared=[str] * 5, clock=str),
        "assumptions",
    )
    pauli = dict(x=int, z=int, phase=int, label=_label(14))
    _match(
        body["frame"],
        dict(
            stabilizers=[pauli] * 12,
            parity=pauli,
            axes=[pauli] * 3,
            rank=int,
            k=int,
            ready=[int, int],
        ),
        "frame",
    )
    channel = dict(
        m=int,
        k=_MATRIX,
        gram=_MATRIX,
        correction=_MATRIX,
        corrected=_MATRIX,
        projected_meter=int,
        pending=[],
    )
    _match(
        body["action"],
        dict(
            gates_sha256=_hash,
            cx_images=[dict(pauli, label=_label(16))] * 18,
            phase_images=[pauli] * 16,
            outcomes=[channel] * 2,
        ),
        "action",
    )
    _tables(body, parent, inspection=True)


def _parent(body):
    _match(body["pins"], PINS, "pins")
    parent = body["parent"]
    check(digest(parent) == PINS["measurement"], "measurement_pin")
    source = parent["body"]
    ports = source["ports"]["body"]
    phase = ports["operations"]["S"]["gates"]
    check(
        digest(source["ports"]) == PINS["ports"]
        and digest(ports["frame"]) == PINS["frame"]
        and digest(source["ssip"]) == PINS["ssip"]
        and digest(phase) == PINS["phase_gates"],
        "source",
    )
    return phase


def _instrument(obj, phase):
    fields(obj, "data resource axes magic gates depends latency", "instrument")
    _match(obj["data"], list(range(14)), "data")
    _match(obj["resource"], 15, "resource")
    _match(obj["latency"], 2, "latency")
    _match(
        obj["depends"],
        dict(consume=["data_ready", "herald_ok", "port_open", "issue"], correct=["m_ready"]),
        "depends",
    )
    _match(obj["axes"], [_label(14)] * 3, "axes")
    _match(obj["magic"], [_COMPLEX] * 2, "magic")
    _match(obj["magic"], _MAGIC_WIRE, "magic")
    gates = obj["gates"]
    fields(gates, "cx mz if_zero if_one", "gates")
    _match(gates["cx"], [["CX", q, 15] for q in (0, 5, 6)], "cx")
    _match(gates["mz"], [["MZ", 15, "m"]], "meter")
    _match(gates["if_zero"], [], "even")
    _match(gates["if_one"], phase, "odd")


def _claims(actual, rows, extra=()):
    for claim, row in zip(actual, rows, strict=True):
        fields(claim, " ".join(k for k in row if k not in extra), "columns")
        for k, v in claim.items():
            _match(v, row[k], k)


def _prepare(raw, pin, max_work):
    require(type(max_work) is int and 0 <= max_work <= MAX_WORK, "limit")
    require(type(pin) is str and re.fullmatch("[0-9a-f]{64}", pin), "pin")
    b = _admit(raw, INPUT, CANDIDATE)
    require(sha256(raw).hexdigest() == pin, "binding")
    fields(b, "request parent pins instrument model cases claims", "body")
    require(max_work >= WORK, "work", "budget_exhausted")
    claims = b["claims"]
    fields(claims, "ideal paths summary", "claims")
    _parameters(b["request"], b["cases"])
    _match(b["model"], _MODEL, "model")
    phase = _parent(b)
    _tables(claims, b["parent"])
    _instrument(b["instrument"], phase)
    return b


def _replay(b, pin):
    gates = b["instrument"]["gates"]
    claims = b["claims"]
    proof = measurement.certify(wire(b["parent"]), PINS["measurement"], max_work=832_160)
    check(sha256(proof).hexdigest() == PINS["inspection"], "parent_proof")
    parent = read(proof, measurement.OUTPUT)["body"]
    check(
        parent["status"] == "checked" and parent["scope"] == "ideal_steane_joint_z", "parent_scope"
    )
    frame, action, ideal = injection.replay(parent, gates)
    paths, summary = ledger.replay(ideal, gates)
    _match(b["instrument"]["axes"], [a["label"] for a in parent["instrument"]["axes"]], "axes")
    _claims(claims["ideal"], ideal)
    _claims(claims["paths"], paths, ("inventory", "events"))
    _claims(claims["summary"], summary, ("on_time_by_s",))
    result = envelope(
        INSPECTION,
        dict(
            status="checked",
            scope="ideal_and_nominal_only",
            candidate=pin,
            pins=PINS,
            request=REQUEST,
            work=WORK,
            frame=frame,
            action=action,
            ideal=ideal,
            paths=paths,
            summary=summary,
            assumptions=dict(
                model=ledger.model(),
                cases=ledger.cases(),
                source="nominal-herald-v1",
                declared=[
                    "independent_attempts",
                    "perfect_product_state",
                    "lossless_storage",
                    "instant_handoff",
                    "failure_isolated",
                ],
                clock="abstract_slot",
            ),
        ),
    )
    read(result, OUTPUT)
    return result


def certify(raw, pin, *, max_work=MAX_WORK):
    return _replay(_prepare(raw, pin, max_work), pin)


def inspect(raw, pin, inspection, *, max_work=MAX_WORK):
    body = _admit(inspection, OUTPUT, INSPECTION)
    candidate = _prepare(raw, pin, max_work)
    _inspection(body, candidate["parent"])
    expected = _replay(candidate, pin)
    check(inspection == expected, "inspection_mismatch")
    return dict(status="checked", candidate=pin, inspection=sha256(expected).hexdigest())
