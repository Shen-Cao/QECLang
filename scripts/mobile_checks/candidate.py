"""Bounded example using a single moving tweezer and a return trip for each operand."""

from hashlib import sha256
from time import monotonic_ns

from static_checks import candidate as grid
from static_checks.contract import SECONDS, require, wire

from .contract import GRID, PROGRAM, bind


def _compile(task, deadline, limit):
    r, ir = task.resources, task.ir
    width = ir["n_qubits"]
    home = [(i + task.request["seed"]) % width for i in range(width)]
    coord = r["sites"]
    rounds, cycles, waits = [], [], []
    phase = []
    count = now = active = travel = distance = flights = two = start = 0
    cut = ready = active_at_cut = 0
    cells = []
    total = (width - ir["n_data"]) * task.request["rounds"] + ir["n_data"]

    def emit(g, sites, dt, *args):
        nonlocal count, now, active
        if monotonic_ns() >= deadline:
            raise TimeoutError
        if count >= limit:
            raise grid._Limit
        phase.append([now, now + dt, g, sites, r["locks"][g], *args])
        count += 1
        now += dt
        active += (2 if g == "CX" else 1) * dt

    def shuttle(a, b):
        nonlocal distance, flights, travel
        src, dst = sorted((a, b))
        x, y = coord[src]
        u, v = coord[dst]
        rail = x + 1 if x + 1 != u else x - 1
        lane = r["corridor_y"]["readout" if v < 0 else "entangling"]
        legs = [1, abs(y - lane), abs(rail - u), abs(v - lane)]
        dt = 2 + sum((d + 11) // 12 for d in legs) * 2 * r["flight_ratio"]
        emit("MOVE", [a, b], dt, rail)
        flights += 1
        distance += sum(legs)
        travel += dt

    for op in ir["operations"]:
        if op["probability"] is not None:
            continue
        g = op["name"]
        if g == "TICK":
            rounds.append(phase)
            phase = []
            cycles.append(cut - start)
            if len(rounds) < task.request["rounds"]:
                waits.append(now - cut)
            start = now
            continue
        q = home[op["targets"][0]]
        if g == "CX":
            t = home[op["targets"][1]]

            def horizontal(pair):
                return abs(coord[q][0] - coord[pair[0]][0]) + abs(coord[t][0] - coord[pair[1]][0])

            a, b = min(r["gate_pairs"], key=horizontal)
            shuttle(q, a)
            shuttle(t, b)
            emit(g, [a, b], 2)
            shuttle(b, t)
            shuttle(a, q)
            two += 1
        elif g in ("M", "MX"):
            if g == "MX":
                emit("H", [q], 1)
            shuttle(q, 260)
            cells.append(total - 1 - len(cells))
            ready = now + 5
            emit("M", [260], 3, cells[-1], ready)
            if len(rounds) < task.request["rounds"]:
                cut, active_at_cut = now, active
            shuttle(260, q)
        else:
            emit(g, [q], 1)

    def remap(key):
        return [[cells[i] for i in support] for support in ir[key]]

    costs = dict(
        peak_sites=width,
        cx=two,
        swap=0,
        move=flights,
        transfers=2 * flights,
        distance_um=distance,
        transport_slots=travel,
        idle_site_slots=width * cut - active_at_cut,
        cycle_slots=cycles,
        inter_round_waits=waits,
        extraction_slots_total=cut,
        setup_slots=0,
        readout_slots=now - cut,
        output_ready=ready,
        program_slots=now,
    )
    return dict(
        initial_map=home,
        final_map=home,
        rounds=rounds,
        readout=phase,
        detectors=remap("detectors"),
        observables=remap("observables"),
        costs=costs,
    )


def produce(name, code, basis, rounds, seed, profile, e4, *, seconds=SECONDS, max_events=None):
    task = bind(name, code, basis, rounds, seed, profile, e4)
    ceiling = task.request["max_events"]
    if max_events is None:
        max_events = ceiling
    require(type(max_events) is int and 0 <= max_events <= ceiling, "event_limit")
    require(type(seconds) is int and 0 <= seconds <= SECONDS, "time_limit")
    compile_plan = grid._compile if name == GRID else _compile
    start = monotonic_ns()
    deadline = start + seconds * 10**9
    plan = None
    try:
        plan = compile_plan(task, deadline, max_events)
        status = "candidate"
    except grid._Limit:
        status = "budget_exhausted"
    except TimeoutError:
        status = "timeout"
    elapsed = monotonic_ns() - start
    if elapsed >= seconds * 10**9:
        status, plan = "timeout", None
    body = dict(
        request=task.request,
        status=status,
        plan=plan,
        producer=dict(name="grid-prefix" if name == GRID else "single-tweezer", version="1"),
        event_limit=max_events,
        seconds=seconds,
        compiler_seconds=elapsed / 10**9,
    )
    record = dict(schema=PROGRAM, body=body)
    return wire({**record, "sha256": sha256(wire(record)).hexdigest()})
