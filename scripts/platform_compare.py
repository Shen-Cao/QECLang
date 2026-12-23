"""Check a pinned archive of static and zoned memory programs in synthetic slots."""

from hashlib import sha256
import json
from pathlib import Path
import re
import sys

if __name__ == "__main__":
    scripts = Path(__file__).resolve().parent
    sys.path[:0] = [str(scripts), str(scripts.parent / "src")]

from memory_checks.packet import LIMITS as SOURCE_LIMITS
from mobile_checks import reader as zoned
from platform_checks.replay import recount
from qeclang.workflow.json_input import JSONLimits
from static_checks import reader as grid
from static_checks.contract import (
    PROFILE_LIMITS,
    PROGRAM_LIMITS,
    Rejection,
    equal,
    fields,
    read,
    require,
    wire,
)
from static_memory import _Parser, _read, _reject, _send

SCHEMA = "qeclang.memory.d1.v1"
PROFILES = ("grid16", "aod1", "aod10")
SEEDS = (31, 37, 41, 43)
LIMITS = JSONLimits(1_000_000, 150_000, 16, 256, 64)


def _hash(raw):
    return sha256(raw).hexdigest()


def _inputs(small):
    for name in PROFILES:
        yield name, PROFILE_LIMITS
    for code in ("steane",) if small else ("steane", "target", "a2"):
        for t in (1, 3) if code == "steane" else (3,):
            for b in "xz":
                key = f"{code}-{b}-{t}"
                yield key, SOURCE_LIMITS
                if code != "steane":
                    yield f"star-{code}-{b}", PROFILE_LIMITS
                for p in PROFILES:
                    for seed in (31,) if code == "steane" else SEEDS:
                        yield f"{p}-{key}-{seed}", PROGRAM_LIMITS
                        yield f"{p}-{key}-{seed}-check", PROFILE_LIMITS


class Archive:
    """Commit to the closed filename set, then verify each bounded read at use."""

    def __init__(self, root, small, digest):
        require(re.fullmatch("[0-9a-f]{64}", digest), "digest")
        self.root = root
        self.limits = {key + ".log": limits for key, limits in _inputs(small)}
        self.hashes = {name: _hash(self._load(name)) for name in sorted(self.limits)}
        inventory = "".join(f"{h}  {name}\n" for name, h in self.hashes.items())
        require(_hash(inventory.encode("ascii")) == digest, "archive_digest")

    def _load(self, name):
        limit = self.limits[name]
        path = self.root / name
        require(path.is_file(), "input_file")
        raw = _read(path, limit)
        require(len(raw) <= limit.max_bytes, "byte_limit", "budget_exhausted")
        return raw

    def __getitem__(self, key):
        name = key + ".log"
        raw = self._load(name)
        require(_hash(raw) == self.hashes[name], "changed_input")
        return raw


def _candidate(files, platform, profile, task, seed, source):
    code, basis, t = task
    key = f"{platform}-{code}-{basis}-{t}-{seed}"
    raw = files[key]
    static = platform == "grid16"
    if static and t == 3:
        result = grid.inspect(code, basis, seed, profile, raw, source)
    else:
        result = zoned.inspect(platform, code, basis, t, seed, profile, source, raw)
    saved = files[key + "-check"]
    require(wire(result) == saved, "inspection_mismatch")
    # The profile readers have admitted both immutable byte strings.
    body = json.loads(raw)["body"]
    require(
        body["seconds"] == 60 and body["event_limit"] == (130000 if static else 30000),
        "comparison_budget",
    )
    family = "grid-prefix" if static else "single-tweezer"
    equal(body["producer"], dict(name=family, version="1"), "family")
    row = dict(
        id=key,
        **body["request"],
        status=result["status"],
        violation=result["violation"],
        compiler_seconds=body["compiler_seconds"],
        producer=body["producer"],
        evidence_ref=_hash(raw),
        inspection_ref=_hash(saved),
    )
    if result["status"] != "checked":
        return dict(**row, failure_class="reported_limit", final_map=None, costs=None)
    src = json.loads(source)["body"]
    return dict(**row, failure_class=None, **recount(body, src, result))


def _panel(files, profiles, code, basis, rounds):
    key = f"{code}-{basis}-{rounds}"
    source = files[key]
    task = code, basis, rounds
    seeds = (31,) if code == "steane" else SEEDS
    rows = []
    if code != "steane":
        star = grid.star(code, basis, profiles["grid16"], source)
        require(wire(star) == files[f"star-{code}-{basis}"], "star_record")
        require(
            star["status"] == "infeasible"
            and all(d == dict(required=10, available=4) for d in star["degree"].values()),
            "degree",
        )
    for seed in seeds:
        group = [_candidate(files, p, profiles[p], task, seed, source) for p in PROFILES]
        rows.extend(group)
        ok = [r for r in group if r["status"] == "checked"]
        require(all(r["initial_map"] == ok[0]["initial_map"] for r in ok), "placement")
        require(len({r["route"] for r in ok if r["profile"] != "grid16"}) <= 1, "ratio_route")
        if code == "steane":
            require(
                len(ok) == 3 and all(r["ideal"] == ok[0]["ideal"] for r in ok),
                "small_gate",
                "incomplete",
            )
    for field in ("logical_frame", "source", "e4"):
        require(len({r[field] for r in rows}) == 1, "task")
    panel = dict(
        code=code,
        basis=basis,
        rounds=rounds,
        rows=rows,
        logicals={"steane": 1, "target": 30, "a2": 28}[code],
    )
    if code != "steane":
        panel["direct_star"] = star
    return panel


def _rank(row):
    costs = row["costs"]
    return costs["extraction_slots_total"], costs["cx"], SEEDS.index(row["seed"])


def _comparison(panels):
    # A partial pool does not silently shrink the set of competitors.
    if not all(r["status"] == "checked" for panel in panels for r in panel["rows"]):
        return None
    selected = {}
    for panel in panels:
        keys = {}
        for p in PROFILES:
            choices = (r for r in panel["rows"] if r["profile"] == p)
            keys[p] = min(choices, key=_rank)["id"]
        selected[panel["code"] + "-" + panel["basis"]] = keys
    return selected


def build(root, digest, small=False):
    files = Archive(root, small, digest)
    profiles = {p: files[p] for p in PROFILES}
    gates = [_panel(files, profiles, "steane", b, t) for t in (1, 3) for b in "xz"]
    panels = (
        [] if small else [_panel(files, profiles, c, b, 3) for c in ("target", "a2") for b in "xz"]
    )
    for code in {p["code"] for p in gates + panels}:
        matching = [p["rows"][0] for p in gates + panels if p["code"] == code]
        for field in ("source", "logical_frame"):
            require(len({r[field] for r in matching}) == 1, "code_binding")
    selected = None if small else _comparison(panels)
    body = dict(
        archive=digest,
        files=files.hashes,
        gate=gates,
        panels=panels,
        selected=selected,
        status="small_only" if small else ("checked" if selected else "incomplete"),
        scope="D1-ideal-structural-slots",
        service="max(output_ready,program_slots)",
        d2="not_run_no_calibration",
        parallel="unsupported",
        missing_parallel_cells=8,
        noise="omitted",
        clocks="reported",
        ranking="none",
    )
    record = dict(schema=SCHEMA, body=body)
    return wire({**record, "sha256": _hash(wire(record))})


def inspect(root, digest, raw, small=False):
    record = read(raw, LIMITS)
    fields(record, "schema body sha256", "record")
    require(record["schema"] == SCHEMA, "schema", "unsupported")
    body = record["body"]
    require(type(body) is dict and body.get("archive") == digest, "binding")
    require(record["sha256"] == _hash(wire(dict(schema=SCHEMA, body=body))), "record_digest")
    # Exact reconstruction closes every nested field, including the selection and omissions.
    require(raw == build(root, digest, small), "comparison_mismatch", "invalid_candidate")
    return wire(
        dict(
            status=body["status"],
            scope=body["scope"],
            record=_hash(raw),
            archive=digest,
            selected=body["selected"],
        )
    )


def main():
    parser = _Parser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("build", "inspect"):
        p = commands.add_parser(name, allow_abbrev=False)
        p.add_argument("directory", type=Path)
        p.add_argument("--digest", required=True)
        p.add_argument("--small", action="store_true")
        if name == "inspect":
            p.add_argument("record", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "build":
            output = build(args.directory, args.digest, args.small)
        else:
            output = inspect(args.directory, args.digest, _read(args.record, LIMITS), args.small)
    except Rejection as exc:
        return _reject(exc.status, exc.reason)
    except OSError:
        return _reject("input_io", "unreadable")
    except Exception:
        return _reject("execution_failed", "unexpected")
    try:
        _send(1, output)
    except OSError:
        return _reject("output_io", "delivery")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
