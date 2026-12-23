"""Replay zoned programs on immutable bytes. The ideal pullback is shared with the grid."""

from collections import Counter
from hashlib import sha256
from itertools import pairwise
import re

from static_checks import reader as grid
from static_checks.contract import SECONDS, equal, fields, read, require, wire

from .contract import GRID, LIMITS, PROGRAM, VERDICT, bind


def _check(ok, reason):
    require(ok, reason, "invalid_candidate")


def _flight(r, src, dst, track, occupied):
    """A rectilinear loaded flight between storage and a work trap, in either direction."""
    home, work = sorted((src, dst))
    zones = r["zones"]
    _check(home in zones["storage"] and work not in zones["storage"], "transport_arc")
    x, y = r["sites"][home]
    u, v = r["sites"][work]
    lo, hi = r["track_x"]
    _check(lo <= track <= hi and track not in (x, u), "track")
    zone = "entangling" if work in zones["entangling"] else "readout"
    lane = r["corridor_y"][zone]
    path = [(x, y), (track, y), (track, lane), (u, lane), (u, v)]
    if src != home:
        path.reverse()
    length = ticks = 0
    for (a, b), (c, d) in pairwise(path):
        # Coordinates and clearance (1 um) are integral. The closest point to
        # a stationary trap on an axis-aligned leg is an integer point.
        steps = abs(c - a) + abs(d - b)
        dx, dy = (c - a) // steps, (d - b) // steps
        for i in range(1, steps + 1):
            _check((a + i * dx, b + i * dy) not in occupied, "path_collision")
        length += steps
        ticks += 1 + (steps - 1) // r["flight_unit"]
    duration = 2 * r["native"]["transfer"] + ticks * r["native"]["CX"] * r["flight_ratio"]
    return length, duration


def _interaction(r, sites, locations):
    a, b = sites
    pair = r["sites"][a], r["sites"][b]

    def squared(p, q):
        return (p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2

    _check(squared(*pair) <= r["pair_max"] ** 2, "interaction_range")
    _check(sites in r["gate_pairs"], "ordered_pair")
    for s in locations:
        if s not in sites:
            _check(
                all(squared(p, r["sites"][s]) >= r["spectator_min"] ** 2 for p in pair),
                "spectator_distance",
            )
            _check(s not in r["zones"]["entangling"], "illuminated_spectator")


def _admit(event, r):
    require(type(event) is list and 5 <= len(event) <= 7, "event")
    start, end, g, sites, locks, *args = event
    require(type(g) is str and g in r["locks"], "operation", "unsupported")
    require(len(args) == {"MOVE": 1, "M": 2}.get(g, 0), "arity")
    require(type(sites) is list and len(sites) == (2 if g in ("MOVE", "CX") else 1), "operands")
    require(all(type(x) is int and x >= 0 for x in (start, end, *sites, *args)), "integer")
    require(all(s < len(r["sites"]) for s in sites), "site")
    _check(len(set(sites)) == len(sites), "same_site")
    _check(locks == r["locks"][g], "resource_locks")
    return start, end, g, sites, args


def _replay(task, plan, limit):
    fields(plan, "initial_map final_map rounds readout detectors observables costs", "plan_fields")
    r, ir = task.resources, task.ir
    width = ir["n_qubits"]
    t = task.request["rounds"]
    require(type(plan["rounds"]) is list and len(plan["rounds"]) == t, "round_count")
    blocks = [*plan["rounds"], plan["readout"]]
    require(all(type(part) is list for part in blocks), "blocks")
    count = sum(map(len, blocks))
    require(count <= limit, "events", "budget_exhausted")
    home = plan["initial_map"]
    require(
        type(home) is list
        and len(home) == width
        and all(type(i) is int and i in r["zones"]["storage"] for i in home),
        "placement",
    )
    _check(len(set(home)) == width, "capacity")
    _check(home == [(q + task.request["seed"]) % width for q in range(width)], "initial_map")
    owners = {site: i for i, site in enumerate(home)}
    xy = list(map(tuple, r["sites"]))
    occupied = {xy[s] for s in home}
    nbits = t * (width - ir["n_data"]) + ir["n_data"]
    cells, used = [], set()
    cycles, waits, physical = [], [], []
    counts = Counter()
    end = ready = active = travel = distance = last_m = 0
    cut = busy_at_cut = 0

    for j, (events, gates) in enumerate(zip(blocks, grid._segments(ir), strict=True)):
        terminal = j == t
        begin = end
        if j:
            _check(begin >= ready, "barrier")
            if not terminal:
                waits.append(begin - last_m)
        pos = 0
        ops = []
        for event in events:
            start, stop, g, sites, args = _admit(event, r)
            _check(start == end, "overlap" if start < end else "gap")
            _check(stop > start, "interval")
            dt = stop - start
            counts[g] += 1
            end = stop
            active += len(sites) * dt if g != "MOVE" else dt
            if g == "MOVE":
                src, dst = sites
                _check(src in owners and dst not in owners, "capacity")
                _check(terminal or pos > 0, "before_reset")
                q = owners[src]
                _check(home[q] in sites, "home_arc")
                length, expected = _flight(r, src, dst, args[0], occupied)
                _check(dt == expected, "transport_duration")
                distance += length
                travel += dt
                owners[dst] = owners.pop(src)
                occupied.remove(xy[src])
                occupied.add(xy[dst])
                # A relabeling into a verified vacancy has the same action on
                # the tracked Pauli support as exchanging with an empty wire.
                ops.append([start, "SWAP", src, dst])
                continue
            _check(all(s in owners for s in sites), "empty_trap")
            _check(dt == r["native"][g], "gate_duration")
            if g == "CX":
                _interaction(r, sites, owners)
            else:
                _check(sites[0] in r["zones"][r["targets"][g]], "gate_zone")
            _check(
                pos < len(gates) and (g, *(owners[s] for s in sites)) == gates[pos],
                "logical_operation",
            )
            pos += 1
            ops.append([start, g, *sites, *args])
            if g == "M":
                cell, ready = args
                _check(cell < nbits and cell not in used, "write_address")
                _check(ready == end + r["measurement_latency"], "latency")
                used.add(cell)
                cells.append(cell)
                last_m = end
                if not terminal:
                    cut, busy_at_cut = end, active

        _check(pos == len(gates), "missing_gate")
        _check(all(home[q] == s for s, q in owners.items()), "return_home")
        _check(len(ops) >= 2 and ops[-2][1] == "M" and ops[-1][1] == "SWAP", "readout_return")
        if not terminal:
            cycles.append(last_m - begin)
        physical.append(ops)

    _check(len(cells) == nbits and end >= ready, "delivery")
    final = [s for s, q in sorted(owners.items(), key=lambda item: item[1])]
    equal(plan["final_map"], final, "final_map", "invalid_candidate")
    for key in ("detectors", "observables"):
        equal(plan[key], [[cells[i] for i in row] for row in ir[key]], key, "invalid_candidate")
    projection = dict(initial_map=home, rounds=physical[:-1], readout=physical[-1])
    parities = grid._ideal(task, projection, cells)
    costs = dict(
        peak_sites=len(owners),
        cx=counts["CX"],
        swap=0,
        move=counts["MOVE"],
        transfers=2 * counts["MOVE"],
        distance_um=distance,
        transport_slots=travel,
        idle_site_slots=width * cut - busy_at_cut,
        cycle_slots=cycles,
        inter_round_waits=waits,
        extraction_slots_total=sum(cycles) + sum(waits),
        setup_slots=0,
        readout_slots=end - cut,
        program_slots=end,
        output_ready=ready,
    )
    fields(plan["costs"], " ".join(costs), "cost_fields")
    equal(plan["costs"], costs, "cost_mismatch", "invalid_candidate")
    return dict(
        costs=costs,
        final_map=final,
        record_to_cell=cells,
        events=count,
        gates=dict(counts),
        ideal_parities=parities,
    )


def inspect(name, code, basis, rounds, seed, profile, e4, program, *, max_events=None):
    data = read(program, LIMITS)
    fields(data, "schema body sha256", "envelope")
    require(data["schema"] == PROGRAM, "version", "unsupported")
    b = data["body"]
    require(data["sha256"] == sha256(wire(dict(schema=PROGRAM, body=b))).hexdigest(), "digest")
    fields(b, "request status plan event_limit seconds compiler_seconds producer", "body")
    fields(b["producer"], "name version", "producer")
    require(
        all(
            type(s) is str and re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", s)
            for s in b["producer"].values()
        ),
        "producer_label",
    )
    status, elapsed = b["status"], b["compiler_seconds"]
    require(status in ("candidate", "timeout", "budget_exhausted"), "status")
    require(type(b["seconds"]) is int and 0 <= b["seconds"] <= SECONDS, "seconds")
    require(type(elapsed) in (int, float) and elapsed >= 0, "compiler_seconds")
    require((elapsed >= b["seconds"]) == (status == "timeout"), "deadline")
    task = bind(name, code, basis, rounds, seed, profile, e4)
    equal(b["request"], task.request, "binding")
    limit = task.request["max_events"]
    if max_events is None:
        max_events = limit
    for n in (max_events, b["event_limit"]):
        require(type(n) is int and 0 <= n <= limit, "limit")
    result = dict(
        schema=VERDICT,
        scope="ideal-structure-only",
        request=task.request,
        evidence_ref=sha256(program).hexdigest(),
        reported={k: b[k] for k in ("producer", "seconds", "event_limit", "compiler_seconds")},
    )
    if status != "candidate":
        require(b["plan"] is None, "partial")
        return dict(**result, status=status, violation="reported_limit", costs=None, final_map=None)
    replay = grid._replay if name == GRID else _replay
    facts = replay(task, b["plan"], min(max_events, b["event_limit"]))
    return dict(**result, status="checked", violation=None, **facts)
