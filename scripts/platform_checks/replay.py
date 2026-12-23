"""Independent ledger for admitted serial programs in the two fixed route families."""

from collections import Counter
from hashlib import sha256

from static_checks.contract import equal, require, wire

from . import ideal

GATES = {"R": 1, "H": 1, "M": 3, "CX": 2, "SWAP": 6}
WORK_X = (21, 23, 33, 35, 21)


def _flight(sites, rail, rho):
    home, work = sorted(sites)
    x, y = 3 * (home % 16), 3 * (home // 16)
    u = WORK_X[work - 256]
    lane, finish = (-9, -15) if work == 260 else (54, 60)
    require(rail == (x - 1 if u == x + 1 else x + 1), "track_policy")
    legs = (abs(rail - x), abs(lane - y), abs(u - rail), abs(finish - lane))
    return sum(legs), 2 + 2 * rho * sum((s + 11) // 12 for s in legs)


def _zoned_family(part):
    """Admit only the return-after-use family, even if another route is legal."""
    i = 0
    while i < len(part):
        gate, sites, _ = part[i]
        if gate in ("R", "H"):
            i += 1
            continue
        require(gate == "MOVE", "outbound")
        a, dock = sites
        if dock == 260:
            pattern = [("MOVE", sites), ("M", [260]), ("MOVE", sites[::-1])]
        else:
            b = part[i + 1][1][0]
            x, y = 3 * (a % 16), 3 * (b % 16)
            left = abs(x - 21) + abs(y - 23)
            right = abs(x - 33) + abs(y - 35)
            require(dock == (256 if left <= right else 258), "dock_policy")
            pattern = [
                ("MOVE", sites),
                ("MOVE", [b, dock + 1]),
                ("CX", [dock, dock + 1]),
                ("MOVE", [dock + 1, b]),
                ("MOVE", sites[::-1]),
            ]
        require([e[:2] for e in part[i : i + len(pattern)]] == pattern, "return_policy")
        i += len(pattern)


def _grid_family(part):
    """Check each control walk through the final edge, including bends at holes."""
    path = []
    for gate, sites, _ in part:
        if gate == "SWAP":
            path.append(sites)
            continue
        if not path:
            continue
        require(gate == "CX", "walk_target")
        path.append(sites)
        a, b = path[0][0], sites[1]
        dy, dx = b // 16 - a // 16, b % 16 - a % 16
        vertical = [16 if dy > 0 else -16] * abs(dy)
        horizontal = [1 if dx > 0 else -1] * abs(dx)
        strides = vertical + horizontal if a // 16 == 15 and b % 16 >= 12 else horizontal + vertical
        require(
            [v - u for u, v in path] == strides
            and all(p[1] == q[0] for p, q in zip(path, path[1:])),
            "control_walk",
        )
        path.clear()
    require(not path, "unfinished_walk")


def recount(body, source, verdict):
    """Reprice physical events. Never use a reported count as an accumulator."""
    request = body["request"]
    plan = body["plan"]
    rho = {"grid16": 0, "aod1": 1, "aod10": 10}[request["profile"]]
    ir = source["ir"]
    width, data = ir["n_qubits"], ir["n_data"]
    placement = [(i + request["seed"]) % width for i in range(width)]
    equal(plan["initial_map"], placement, "placement")
    owners = {p: q for q, p in enumerate(placement)}
    counts = Counter()
    cells, events, cycles, waits = [], [], [], []
    clock = cut = active = active_at_cut = distance = transport = last_m = 0
    route = sha256()
    for index, block in enumerate([*plan["rounds"], plan["readout"]]):
        terminal = index == request["rounds"]
        begin = block[0][0]
        if terminal:
            terminal_start = begin
        elif index:
            waits.append(begin - cut)
            if not rho:
                clock += 2
        require(begin == clock, "barrier_clock")
        part = []
        for item in block:
            if rho:
                start, stop, gate, sites, _, *args = item
            else:
                start, gate, *rest = item
                sites, args = (rest[:1], rest[1:]) if gate == "M" else (rest, [])
            require(start == clock, "event_clock")
            if gate == "MOVE":
                length, dt = _flight(sites, args[0], rho)
                distance += length
                transport += dt
                a, b = sites
                require(a in owners and b not in owners, "transport")
                owners[b] = owners.pop(a)
            else:
                dt = GATES[gate]
                if gate == "SWAP":
                    a, b = sites
                    owners[a], owners[b] = owners[b], owners[a]
            counts[gate] += 1
            active += dt * (2 if gate in ("CX", "SWAP") else 1)
            clock += dt
            if rho:
                require(stop == clock, "duration")
            if gate == "M":
                cell, ready = args
                require(ready == clock + 2, "availability")
                last_m = clock
                cells.append(cell)
                if not terminal:
                    cut, active_at_cut = clock, active
            part.append((gate, sites, args))
        if not terminal:
            cycles.append(cut - begin)
        if rho:
            _zoned_family(part)
        else:
            _grid_family(part)
        # Only time fields, including cell readiness, differ between flight ratios.
        route.update(wire([(g, s, a[:1]) for g, s, a in part]))
        events.extend(part)
    final = [s for s, q in sorted(owners.items(), key=lambda item: item[1])]
    equal(final, plan["final_map"], "permutation")
    equal(cells, list(reversed(range(len(cells)))), "cell_policy")
    equal(cells, verdict["record_to_cell"], "cells")
    equal(dict(counts), verdict["gates"], "totals")
    require(sum(counts.values()) == verdict["events"] <= body["event_limit"], "event_limit")
    require(len(owners) == width and sum(cycles) + sum(waits) == cut, "extraction_clock")
    require(
        clock == sum(GATES[g] * counts[g] for g in GATES) + transport + (0 if rho else sum(waits)),
        "total_clock",
    )
    ready = last_m + 2
    costs = dict(
        peak_sites=width,
        cx=counts["CX"] + 3 * counts["SWAP"],
        swap=counts["SWAP"],
        move=counts["MOVE"],
        idle_site_slots=width * cut - active_at_cut,
        cycle_slots=cycles,
        inter_round_waits=waits,
        extraction_slots_total=cut,
        setup_slots=0,
        readout_slots=clock - cut,
        output_ready=ready,
    )
    if rho:
        costs.update(
            transfers=2 * counts["MOVE"],
            distance_um=distance,
            transport_slots=transport,
            program_slots=clock,
        )
    equal(costs, plan["costs"], "cost_claim")
    equal(costs, verdict["costs"], "cost_verdict")
    terminal_gates = data * (4 if request["basis"] == "x" else 3)
    costs.update(
        program_slots=clock,
        service_slots=max(ready, clock),
        last_m_end=last_m,
        final_return_slots=clock - last_m,
        ancilla_return_slots=terminal_start - cut,
        terminal_gate_slots=terminal_gates,
        terminal_transport_slots=clock - terminal_start - terminal_gates,
        installed_sites=261 if rho else 256,
        data=data,
        ancillas=width - data,
        transfers=2 * counts["MOVE"],
        distance_um=distance if rho else None,
        transport_slots=transport,
    )
    facts = dict(
        costs=costs,
        final_map=final,
        gates=dict(counts),
        events=sum(counts.values()),
        route=route.hexdigest(),
        initial_map=placement,
    )
    if request["code"] == "steane":
        facts["ideal"] = ideal.replay(source, plan, events, cells, bool(rho))
    return facts
