"""Offline replay of static placements. No candidate generator or simulator required."""

from collections import Counter
from hashlib import sha256
import re

from .contract import (
    LIMIT,
    PROGRAM,
    PROGRAM_LIMITS,
    SECONDS,
    VERDICT,
    bind,
    equal,
    fields,
    read,
    require,
    wire,
)


def star(code, basis, profile_bytes, e4):
    """Necessary degree test for one fixed ancilla per check and no relays."""
    require(code != "zz", "star_case", "unsupported")
    task = bind(code, basis, 31, profile_bytes, e4)
    arcs = task.resources["directed_cx"]
    bounds = {}
    for i, sector in enumerate("xz"):
        degrees = Counter(edge[i] for edge in arcs)
        bounds[sector] = dict(
            required=max(map(len, task.checks[sector])), available=max(degrees.values())
        )
    blocked = any(v["required"] > v["available"] for v in bounds.values())
    return dict(
        schema=VERDICT,
        scope="fixed_direct_star",
        request={**task.request, "seed": None},
        degree=bounds,
        status="infeasible" if blocked else "unknown",
        violation="degree" if blocked else None,
        costs=None,
    )


def _check(condition, reason):
    require(condition, reason, "invalid_candidate")


def _check_role(task, layout):
    n = task.ir["n_data"]
    r = task.resources
    require(type(layout) is list and len(layout) == task.ir["n_qubits"], "map_width")
    require(all(type(s) is int and s in r["sites"] for s in layout), "site")
    _check(len(set(layout)) == len(layout), "site_capacity")
    _check(
        set(layout[:n]) <= set(r["data_sites"]) and set(layout[n:]) <= set(r["ancilla_sites"]),
        "site_role",
    )


def _segments(ir):
    """One logical stream per barrier. MX is destructive H followed by Z readout."""
    gates = []
    for op in ir["operations"]:
        if op["probability"] is not None:
            continue
        name = op["name"]
        if name == "TICK":
            yield gates
            gates = []
        elif name == "MX":
            gates.extend([("H", *op["targets"]), ("M", *op["targets"])])
        else:
            gates.append((name, *op["targets"]))
    yield gates


def _ideal(task, plan, cells):
    """Pull each check outcome and each closed data parity back to the initial sites.

    Bit i tracks an independent Pauli, in X-before-Z order. Individual data
    readings need not be deterministic, so propagate their commuting parities.
    """
    ir = task.ir
    rows = [(s, row) for s in "xz" for row in task.checks[s]] * task.request["rounds"]
    masks = {cell: 1 << i for i, cell in enumerate(cells[: len(rows)])}
    if plan["readout"]:
        basis = task.request["basis"]
        end = len(rows)
        for row in task.checks[basis] + [[j - end for j in obs] for obs in ir["observables"]]:
            for j in row:
                cell = cells[end + j]
                masks[cell] = masks.get(cell, 0) ^ (1 << len(rows))
            rows.append((basis, row))

    size = len(task.resources["sites"])
    x, z, sign = [0] * size, [0] * size, 0

    def cx(a, b):
        x[b] ^= x[a]
        z[a] ^= z[b]

    for part in reversed([*plan["rounds"], plan["readout"]]):
        for _, gate, q, *args in reversed(part):
            if gate == "M":
                _check(not (x[q] or z[q]), "output_after_measurement")
                z[q] = masks.get(args[0], 0)
            elif gate == "R":
                _check(not x[q], "random_reset_parity")
                z[q] = 0
            elif gate == "H":
                sign ^= x[q] & z[q]
                x[q], z[q] = z[q], x[q]
            else:
                t = args[0]
                cx(q, t)
                if gate == "SWAP":
                    cx(t, q)
                    cx(q, t)
    expected = {"x": [0] * size, "z": [0] * size}
    for i, (sector, row) in enumerate(rows):
        for j in row:
            expected[sector][plan["initial_map"][j]] |= 1 << i
    _check(not sign and x == expected["x"] and z == expected["z"], "ideal_parity")
    return len(rows)


def _event(item, end, resources, occupants, arcs, allowed):
    require(type(item) is list and len(item) >= 3 and type(item[1]) is str, "event")
    when, g, *args = item
    require(g in ("CX", "R", "H", "M", "SWAP"), "gate", "unsupported")
    arity = 2 if g in ("CX", "SWAP") else 1
    require(len(args) == (3 if g == "M" else arity), "arity")
    require(all(type(i) is int and i >= 0 for i in (when, *args)), "event_integer")
    sites = args[:arity]
    require(all(s in resources["sites"] for s in sites), "site")
    _check(len(set(sites)) == arity and all(s in occupants for s in sites), "occupancy")
    _check(when >= end, "overlap_or_early_start")
    _check(when == end, "unscheduled_gap")
    if arity == 2:
        a, b = sites
        _check((a, b) in arcs, "direction_or_connectivity")
        if g == "SWAP":
            _check((b, a) in arcs, "reverse_arc")
    else:
        _check(sites[0] in allowed[g], "single_target")
    times = resources["native"]
    dt = times["CX"] * 3 if g == "SWAP" else times[g]
    return g, sites, args, dt


def _replay(task, plan, limit):
    fields(plan, "initial_map rounds readout final_map detectors observables costs", "plan_fields")
    parts = plan["rounds"]
    require(type(parts) is list and len(parts) == task.request["rounds"], "rounds")
    blocks = [*parts, plan["readout"]]
    require(all(type(p) is list for p in blocks), "segments")
    total = sum(map(len, blocks))
    require(total <= limit, "events", "budget_exhausted")
    resources = task.resources
    ir = task.ir
    _check_role(task, plan["initial_map"])
    _check_role(task, plan["final_map"])
    layout = plan["initial_map"].copy()
    width = len(layout)
    site_to_line = {s: i for i, s in enumerate(layout)}
    line = task.request["code"] == "zz"
    expected = [0, 2, 1] if line else [(i + task.request["seed"]) % width for i in range(width)]
    _check(layout == expected, "initial_placement")
    arcs = set(map(tuple, resources["directed_cx"]))
    allowed = {g: set(sites) for g, sites in resources["single_site_targets"].items()}
    latency = resources["measurement_latency"]
    nbits = (width - ir["n_data"]) * len(parts) + (0 if line else ir["n_data"])
    cells, used = [], set()
    counts = Counter()
    cycles, waits = [], []
    end = ready = active = extraction_end = 0
    # Fixed global serial order enforces the shared drive/readout exclusion
    # even on disjoint sites. A SWAP owns both endpoints for all three CX.
    for j, (events, gates) in enumerate(zip(blocks, _segments(ir), strict=True)):
        terminal = j == len(parts)
        start = end
        if 0 < j < len(parts):
            start = ready
            waits.append(start - end)
            end = start
        pos = 0
        for item in events:
            g, sites, args, dt = _event(item, end, resources, site_to_line, arcs, allowed)
            end += dt
            if not terminal:
                active += len(sites) * dt
            counts[g] += 1
            if g == "SWAP":
                _check(not terminal and 0 < pos < len(gates), "swap_boundary")
                a, b = sites
                u, v = site_to_line[a], site_to_line[b]
                layout[u], layout[v] = b, a
                site_to_line[a], site_to_line[b] = v, u
                # Only the grid admits a bidirectional pair. All its sites
                # admit both roles, so exchanging occupants preserves typing.
                continue
            _check(pos < len(gates), "extra_operation")
            _check((g, *(site_to_line[s] for s in sites)) == gates[pos], "logical_operation")
            pos += 1
            if g == "M":
                _, cell, available = args
                _check(cell < nbits and cell not in used, "write_address")
                _check(available == end + latency, "measurement_latency")
                cells.append(cell)
                used.add(cell)
                ready = available
        _check(pos == len(gates), "missing_operation")
        if not terminal:
            cycles.append(end - start)
            extraction_end = end

    _check(len(cells) == nbits, "missing_measurement")
    _check(layout == plan["final_map"], "final_map")
    for key in ("detectors", "observables"):
        rows = [[cells[i] for i in row] for row in ir[key]]
        equal(plan[key], rows, key, "invalid_candidate")
    costs = dict(
        peak_sites=len(site_to_line),
        cx=counts["CX"] + counts["SWAP"] * 3,
        swap=counts["SWAP"],
        move=0,
        idle_site_slots=width * extraction_end - active,
        cycle_slots=cycles,
        inter_round_waits=waits,
        extraction_slots_total=extraction_end,
        setup_slots=0,
        readout_slots=end - extraction_end,
        output_ready=ready,
    )
    fields(plan["costs"], " ".join(costs), "cost_fields")
    equal(plan["costs"], costs, "cost_mismatch", "invalid_candidate")
    return dict(
        costs=costs,
        final_map=layout,
        record_to_cell=cells,
        events=total,
        gates=dict(counts),
        ideal_parities=_ideal(task, plan, cells),
    )


def inspect(code, basis, seed, profile_bytes, candidate, e4=None, *, max_events=LIMIT):
    """Reject atomically. Interruptions have no checked trace, costs or feasibility verdict."""
    require(type(max_events) is int and 0 <= max_events <= LIMIT, "reader_limit")
    data = read(candidate, PROGRAM_LIMITS)
    fields(data, "schema body sha256", "envelope")
    require(data["schema"] == PROGRAM, "program_version", "unsupported")
    b = data["body"]
    require(data["sha256"] == sha256(wire(dict(schema=PROGRAM, body=b))).hexdigest(), "digest")
    fields(b, "request producer compiler_seconds event_limit seconds status plan", "body")
    fields(b["producer"], "name version", "producer")
    require(
        all(
            type(v) is str and re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", v)
            for v in b["producer"].values()
        ),
        "producer_label",
    )
    count, seconds, elapsed = b["event_limit"], b["seconds"], b["compiler_seconds"]
    require(type(count) is int and 0 <= count <= LIMIT, "event_limit")
    require(type(seconds) is int and 0 <= seconds <= SECONDS, "time_limit")
    require(type(elapsed) in (float, int) and elapsed >= 0, "compiler_seconds")
    require(b["status"] in ("candidate", "timeout", "budget_exhausted"), "execution_status")
    require((elapsed >= seconds) == (b["status"] == "timeout"), "deadline")
    task = bind(code, basis, seed, profile_bytes, e4)
    equal(b["request"], task.request, "request_binding")
    result = dict(
        schema=VERDICT,
        request=task.request,
        evidence_ref=sha256(candidate).hexdigest(),
        reported=dict(
            producer=b["producer"], compiler_seconds=elapsed, seconds=seconds, event_limit=count
        ),
    )
    if b["status"] != "candidate":
        require(b["plan"] is None, "partial_plan")
        return dict(
            **result, status=b["status"], violation="reported_limit", costs=None, final_map=None
        )
    facts = _replay(task, b["plan"], min(max_events, count))
    return dict(**result, status="checked", violation=None, **facts)
