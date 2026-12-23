"""One bounded layout example. Only the closed line and filled grid prefix are supported."""

from hashlib import sha256
from time import monotonic_ns

from .contract import LIMIT, PROGRAM, SECONDS, bind, require, wire


def _walk(a, b):
    # A horizontal segment on the partial last row could enter a vacant site.
    vertical_first = a // 16 == 15 and b % 16 >= 12
    for stride in (16, 1) if vertical_first else (1, 16):
        delta = (b // stride) % 16 - (a // stride) % 16
        step = stride if delta > 0 else -stride
        for _ in range(abs(delta)):
            a += step
            yield a


class _Limit(Exception):
    pass


def _compile(task, deadline, limit):
    ir, spec = task.ir, task.request
    line = spec["code"] == "zz"
    size = ir["n_qubits"]
    initial = [0, 2, 1] if line else [(q + spec["seed"]) % size for q in range(size)]
    layout = initial.copy()
    occupant = {p: q for q, p in enumerate(layout)}
    total = (size - ir["n_data"]) * spec["rounds"] + (0 if line else ir["n_data"])
    cells = list(reversed(range(total)))
    now = count = busy = swaps = cx = written = 0
    durations = task.resources["native"]
    latency = task.resources["measurement_latency"]
    rounds, cycles, waits, events = [], [], [], []
    start = 0

    def emit(g, *sites):
        nonlocal now, count, busy, swaps, cx, written
        if monotonic_ns() >= deadline:
            raise TimeoutError
        if count >= limit:
            raise _Limit
        count += 1
        dt = 3 * durations["CX"] if g == "SWAP" else durations[g]
        item = [now, g, *sites]
        now += dt
        if g == "M":
            item.extend((cells[written], now + latency))
            written += 1
        if g == "SWAP":
            swaps += 1
            cx += 3
        elif g == "CX":
            cx += 1
        if len(rounds) < spec["rounds"]:
            busy += len(sites) * dt
        events.append(item)

    for op in ir["operations"]:
        if monotonic_ns() >= deadline:
            raise TimeoutError
        if op["probability"] is not None:
            continue
        name = op["name"]
        if name == "TICK":
            rounds.append(events)
            events = []
            cycles.append(now - start)
            if len(rounds) < spec["rounds"]:
                waits.append(latency)
                now += latency
            start = now
            continue
        q = op["targets"][0]
        if name == "CX":
            target = layout[op["targets"][1]]
            if not line:
                for nxt in _walk(layout[q], target):
                    if nxt == target:
                        break
                    prev, other = layout[q], occupant[nxt]
                    emit("SWAP", prev, nxt)
                    occupant[prev], occupant[nxt] = other, q
                    layout[other], layout[q] = prev, nxt
            emit("CX", layout[q], target)
        elif name == "MX":
            emit("H", layout[q])
            emit("M", layout[q])
        else:
            emit(name, layout[q])

    def remap(rows):
        return [[cells[i] for i in row] for row in rows]

    costs = dict(
        peak_sites=size,
        cx=cx,
        swap=swaps,
        move=0,
        idle_site_slots=size * start - busy,
        cycle_slots=cycles,
        inter_round_waits=waits,
        extraction_slots_total=start,
        setup_slots=0,
        readout_slots=now - start,
        output_ready=now + latency,
    )
    return dict(
        initial_map=initial,
        rounds=rounds,
        readout=events,
        final_map=layout,
        detectors=remap(ir["detectors"]),
        observables=remap(ir["observables"]),
        costs=costs,
    )


def produce(code, basis, seed, profile_bytes, e4=None, *, max_events=LIMIT, seconds=SECONDS):
    task = bind(code, basis, seed, profile_bytes, e4)
    require(type(max_events) is int and 0 <= max_events <= LIMIT, "event_limit")
    require(type(seconds) is int and 0 <= seconds <= SECONDS, "time_limit")
    start = monotonic_ns()
    deadline = start + seconds * 10**9
    plan = None
    try:
        plan = _compile(task, deadline, max_events)
        status = "candidate"
    except _Limit:
        status = "budget_exhausted"
    except TimeoutError:
        status = "timeout"
    end = monotonic_ns()
    if end >= deadline:
        status, plan = "timeout", None
    body = dict(
        request=task.request,
        producer=dict(name="grid-prefix", version="1"),
        compiler_seconds=(end - start) / 10**9,
        event_limit=max_events,
        seconds=seconds,
        status=status,
        plan=plan,
    )
    record = dict(schema=PROGRAM, body=body)
    return wire({**record, "sha256": sha256(wire(record)).hexdigest()})
