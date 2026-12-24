"""Admit a fixed four-site XX instrument and replay it without any producer."""

from hashlib import sha256
from math import gcd
import re

from port_checks.contract import digest, envelope
from port_checks.reader import check
from qeclang.analysis.frame_io import import_logical_frame
from qeclang.catalog import build_reference
from qeclang.codes import SparseCSSCode
from qeclang.io import to_dict
from qeclang.workflow.json_input import JSONLimits
from static_checks.contract import equal, fields, read, require

from . import branches

CANDIDATE = "qeclang.four_site_xx.v1"
INSPECTION = "qeclang.four_site_xx.inspection.v1"
INPUT = JSONLimits(400_000, 100_000, 20, 256, 32)
OUTPUT = JSONLimits(500_000, 120_000, 20, 256, 32)
WORK = 262_144 + 256 * (512 * 256 + 16_384)
MAX_WORK = 40_000_000
CODE = "7cbb74b264d3ebff39ec558c98fdaebd2da3c9ca82fa7339203124f17d4019e9"
FRAME = "22ae537aa007b2166561628d3c5e24d9d280f27c35538a2638bc413f6c968e9c"


def _admit(raw, limits, schema):
    obj = read(raw, limits)
    fields(obj, "schema body sha256", "envelope")
    require(type(obj["schema"]) is str, "schema")
    require(obj["schema"] == schema, "schema", "unsupported")
    require(obj["sha256"] == digest(dict(schema=schema, body=obj["body"])), "digest")
    return obj["body"]


def _shape(obj, form, reason):
    """Reader-owned patterns. Never infer sizes from submitted counts."""
    if isinstance(form, type):
        require(type(obj) is form, reason)
    elif callable(form):
        require(form(obj), reason)
    elif type(form) is dict:
        require(type(obj) is dict and obj.keys() == form.keys(), reason)
        for k, v in form.items():
            _shape(obj[k], v, reason)
    else:
        require(type(obj) is list and len(obj) == len(form), reason)
        for item, spec in zip(obj, form, strict=True):
            _shape(item, spec, reason)


def _integer(limit):
    return lambda v: type(v) is int and 0 <= v <= limit


def _pattern(regex):
    return lambda v: type(v) is str and re.fullmatch(regex, v)


_LABEL = _pattern(r"[+-][IXYZ]{8}")
_HASH = _pattern(r"[0-9a-f]{64}")
_TIME = _integer(64)
_BIT = _integer(1)
_SITE = _integer(8)
_AXES = [dict.fromkeys("XYZ", _LABEL)] * 3


def _source(source):
    fields(source, "id origin code frame code_sha256 frame_sha256", "source")
    _shape(
        source["code"],
        dict(schema=str, kind=str, name=str, n=int, hx=[[int] * 4], hz=[[int] * 4]),
        "code",
    )

    def matrix(n):
        return dict(ncols=int, rows=[str] * n)

    rank = dict(u=matrix(1), v=matrix(1), w=matrix(1), z=matrix(4))
    _shape(
        source["frame"],
        dict(
            schema=str,
            source=_HASH,
            n=int,
            k=int,
            rank_x=rank,
            rank_z=rank,
            x_logicals=[[int, int]] * 2,
            z_logicals=[[int, int]] * 2,
        ),
        "frame",
    )
    for k, pin, schema in (
        ("code", CODE, "qeclang.code.v1"),
        ("frame", FRAME, "qeclang.logical_frame.v1"),
    ):
        require(source[k]["schema"] == schema, "schema", "unsupported")
        require(digest(source[k]) == source[k + "_sha256"], "source_digest")
        check(source[k + "_sha256"] == pin, k)
    require(type(source["id"]) is str and type(source["origin"]) is str, "origin")
    check(source["id"] == "css_4_2_2" and source["origin"] == "hand-encoder-xx-v1", "origin")


def _truth(rows):
    require(type(rows) is list and len(rows) == 256, "rows")
    for index, row in enumerate(rows):
        fields(row, "input branches", "truth")
        require(type(row["input"]) is str and re.fullmatch("[01+i]{4}", row["input"]), "input")
        pair = row["branches"]
        require(type(pair) is list and len(pair) == 2, "outcomes")
        for s, b in enumerate(pair):
            fields(b, "s probability before after", "outcome")
            require(_BIT(b["s"]), "bit")
            _shape(b["probability"], [int, int], "probability")
            n, d = b["probability"]
            require(0 <= n <= d and d > 0 and gcd(n, d) == 1, "probability")
            # Positional null mask only. Both weights must still be derived.
            for key in ("before", "after"):
                v = b[key]
                if 136 + 16 * s <= index < 140 + 16 * s:
                    require(v is None, "empty")
                else:
                    require(
                        type(v) is list
                        and len(v) == 65
                        and all(type(x) is int and -1 <= x <= 1 for x in v),
                        "moments",
                    )


def _gates(actual, expected):
    require(type(actual) is list and len(actual) == len(expected), "gate_count")
    duration = 0
    for gate, want in zip(actual, expected, strict=True):
        require(type(gate) is list and gate and type(gate[0]) is str, "gate")
        name = gate[0]
        require(name in ("H", "S", "CX", "MZ"), "operation", "unsupported")
        _shape(gate, [str, _SITE, _SITE] if name == "CX" else [str, _SITE], "operands")
        check(gate == want, "gate_order")
        duration += {"CX": 2, "MZ": 3}.get(name, 1)
    return duration


def _encoder(q):
    return [["CX", q, q + 3], ["CX", q + 1, q + 3], ["H", q + 2]] + [
        ["CX", q + 2, q + j] for j in (0, 1, 3)
    ]


def _program(body):
    p = body["program"]
    fields(
        p,
        "inputs zero outputs discard cell latency available events branches parity axes",
        "program",
    )
    require(digest(p) == body["program_sha256"], "program_digest")
    for name, sites in (
        ("inputs", [0, 1, 4, 5]),
        ("zero", [2, 3, 6, 7, 8]),
        ("outputs", list(range(8))),
        ("discard", [8]),
    ):
        _shape(p[name], [_SITE] * len(sites), name)
        check(p[name] == sites, name)
    require(type(p["cell"]) is str and _TIME(p["latency"]) and _TIME(p["available"]), "clock")
    check(p["cell"] == "s" and p["latency"] == 2, "feedback")
    stages = [
        ("encode_a", _encoder(0)),
        ("encode_b", _encoder(4)),
        ("phase_a", [["S", q] for q in range(4)]),
        ("open", [["H", 8]]),
        ("couple", [["CX", 8, q] for q in (0, 3, 4, 7)]),
        ("close", [["H", 8]]),
        ("read", [["MZ", 8]]),
    ]
    _shape(p["events"], [list] * 7, "stages")
    now, after = 0, []
    for row, (name, gates) in zip(p["events"], stages, strict=True):
        _shape(row, [str, _TIME, _TIME, [str] * len(after), list], "stage")
        end = now + _gates(row[4], gates)
        check(row[:3] == [name, now, end], "schedule")
        check(row[3] == after, "dependency")
        now, after = end, [name]
    ready = now + p["latency"]
    check(ready == p["available"], "available")
    _shape(
        p["branches"],
        [
            dict(
                s=_BIT,
                eigenvalue=int,
                frame=_LABEL,
                start=_TIME,
                end=_TIME,
                after=[str],
                gates=list,
            )
        ]
        * 2,
        "branches",
    )
    for s, b in enumerate(p["branches"]):
        check(b["s"] == s and b["eigenvalue"] == (-1) ** s, "branch")
        check(b["after"] == after, "dependency")
        check(b["start"] >= ready, "early_feedback")
        length = _gates(b["gates"], [["S", q] for q in (5, 5, 7, 7)] if s else [])
        check([b["start"], b["end"]] == [ready, ready + length], "closure")
        check(b["frame"] == ("+IIIIIZIZ" if s else "+IIIIIIII"), "frame_update")
    require(_LABEL(p["parity"]), "parity")
    check(p["parity"] == "+XIIXXIIX", "parity")
    _shape(p["axes"], _AXES, "axes")
    # Fix physical supports now. Compare derived signs only after both replays.
    for row, labels in zip(
        p["axes"],
        [
            ("XIIXIIII", "XZIYIZIZ", "IZIZIZIZ"),
            ("IXIXIIII", "ZXIYIIII", "ZIIZIIII"),
            ("IIIIIXIX", "IIIIZXIY", "IIIIZIIZ"),
        ],
        strict=True,
    ):
        check(tuple(row[k][1:] for k in "XYZ") == labels, "axes")


def _proof(b, pin):
    fields(
        b,
        "status scope candidate work code_sha256 frame_sha256 program_sha256 program action instrument truth checks",
        "inspection",
    )
    require(
        type(b["status"]) is str and type(b["scope"]) is str and type(b["work"]) is int,
        "inspection",
    )
    for k, expected in (("candidate", pin), ("code_sha256", CODE), ("frame_sha256", FRAME)):
        require(_HASH(b[k]) and b[k] == expected, "binding")
    image = dict(x=_integer(255), z=_integer(255), phase=_integer(3), label=_LABEL)
    _shape(b["action"], dict(encode_images=[image] * 12, phase_images=[image] * 12), "images")
    correction = dict(s=_BIT, before=_LABEL, applied=_LABEL, after=_LABEL, ready=_TIME, pending=[])
    _shape(
        b["instrument"],
        dict(
            stabilizers=[_LABEL] * 4,
            meter_pullback=_pattern("[+-][IXYZ]{9}"),
            parity=_LABEL,
            axes=_AXES,
            ranks=[int] * 3,
            logical_counts=[int] * 2,
            corrections=[correction] * 2,
        ),
        "instrument",
    )
    _shape(
        b["checks"],
        dict(
            methods=[str, str],
            meter_factor=str,
            zero_probability=str,
            order=str,
            conditional_rank=int,
            rows=int,
            nonzero=int,
        ),
        "checks",
    )
    _program(b)
    _truth(b["truth"])


def _prepare(raw, pin, max_work):
    require(type(max_work) is int and 0 <= max_work <= MAX_WORK, "limit")
    require(_HASH(pin), "pin")
    b = _admit(raw, INPUT, CANDIDATE)
    require(sha256(raw).hexdigest() == pin, "binding")
    fields(b, "source program program_sha256 truth", "body")
    require(max_work >= WORK, "work", "budget_exhausted")
    _source(b["source"])
    _program(b)
    _truth(b["truth"])
    return b


def _replay(b, pin):
    code = build_reference("css_4_2_2", max_qubits=4, max_checks=2, max_bits=4096)
    equal(to_dict(code), b["source"]["code"], "code", "invalid_candidate")
    frame = import_logical_frame(
        SparseCSSCode.from_packed(code),
        b["source"]["frame"],
        max_bits=4096,
        max_work=4096,
        max_axis=4,
        max_nonzeros=16,
    )
    check(
        frame.x_logicals.rows == ((0, 3), (1, 3)) and frame.z_logicals.rows == ((1, 3), (0, 3)),
        "representatives",
    )
    program = b["program"]
    action, instrument, truth = branches.replay(code, frame, program)
    check(program["axes"] == instrument["axes"], "axis_sign")
    check(b["truth"] == truth, "truth_table")
    rows = [branch for row in truth for branch in row["branches"]]
    checks = dict(
        methods=["signed_projection", "integer_amplitudes"],
        meter_factor="|s>",
        zero_probability="no_state",
        order="Rbd:IXYZ",
        conditional_rank=8,
        rows=len(rows),
        nonzero=sum(row["before"] is not None for row in rows),
    )
    result = envelope(
        INSPECTION,
        dict(
            status="checked",
            scope="ideal_four_site_xx",
            candidate=pin,
            work=WORK,
            code_sha256=CODE,
            frame_sha256=FRAME,
            program_sha256=digest(program),
            program=program,
            action=action,
            instrument=instrument,
            truth=truth,
            checks=checks,
        ),
    )
    read(result, OUTPUT)
    return result


def certify(raw, pin, *, max_work=MAX_WORK):
    return _replay(_prepare(raw, pin, max_work), pin)


def inspect(raw, pin, inspection, *, max_work=MAX_WORK):
    b = _prepare(raw, pin, max_work)
    _proof(_admit(inspection, OUTPUT, INSPECTION), pin)
    expected = _replay(b, pin)
    check(inspection == expected, "inspection_mismatch")
    return dict(status="checked", candidate=pin, inspection=sha256(expected).hexdigest())
