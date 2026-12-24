"""A finite tree for one heralded request. All clocks are absolute slots."""

from collections import Counter
from fractions import Fraction as F

from port_checks.reader import check
from static_checks.contract import require


def _quantity(value, unit):
    return dict(value=value, unit=unit, source="nominal-herald-v1")


def model():
    unknown = (
        "output_quality measured_yield raw_quality factory_circuit factory_rounds "
        "storage_decay routing controller_overhead noise calibration physical_cycle "
        "logical_error_budget peak_factory_qubits sustained_throughput"
    )
    return dict(
        id="nominal-herald-v1",
        policy="first_success_stop",
        factory_count=_quantity(1, "factory"),
        width=_quantity(4, "factory_position"),
        attempt_limit=_quantity(2, "attempt"),
        herald_delay=_quantity(2, "slot"),
        buffer_capacity=_quantity(1, "state"),
        initial=_quantity(0, "state"),
        final=_quantity(0, "state"),
        recycle=_quantity(0, "state"),
        unknown=dict.fromkeys(unknown.split(), "unknown"),
    )


def cases():
    return [
        dict(
            id=name,
            prepare=_quantity(d, "slot"),
            open=_quantity(g, "absolute_slot"),
            **{"yield": _quantity(p, "probability")},
        )
        for name, p, d, g in [
            ("B", [3, 4], 4, 148),
            ("Y", [1, 2], 4, 148),
            ("C", [3, 4], 6, 148),
            ("G", [3, 4], 4, 152),
        ]
    ]


def _ratio(n):
    return [n.numerator, n.denominator]


def _add(events, kind, start, duration, *targets):
    i = len(events)
    require(i < 32, "events", "budget_exhausted")
    check(not i or events[-1][3] <= start, "predecessor")
    end = start + duration
    events.append([i, kind, start, end, list(targets), [i - 1] if i else []])
    return end


def _account(events, attempts, r, m, tau):
    """Integrate the event trace. A transfer counts even at zero residence."""
    histogram = Counter()
    stock = []
    held = None
    factory = busy = work = buffer = 0
    for _, kind, start, end, targets, _ in events:
        histogram[kind] += 1
        duration = end - start
        if kind in ("prepare", "herald"):
            factory += duration
        elif kind in ("enqueue", "issue"):
            token = targets[-1]
            if kind == "enqueue":
                check(held is None, "capacity")
                held = token
            else:
                check(held == token, "ownership")
                buffer += start - stock[-1][0]
                held = None
            stock.append([start, len(attempts), 1 if held else -1, int(held is not None)])
        elif kind in ("CX", "S", "S_DAG"):
            busy += duration
        if "q15" in targets:
            work += duration
    a = histogram["prepare"]
    c = histogram["issue"]
    bad = histogram["reject"]
    check(a == len(attempts) == histogram["herald"] == c + bad, "material")
    check(
        held is None and histogram["enqueue"] == c == histogram["MZ"] == histogram["discard"] <= 1,
        "conservation",
    )
    end = events[-1][3]
    elapsed = end - r
    wait = (stock[-1][0] if stock else end) - r
    check(factory == a * tau and wait == factory + buffer, "waiting")
    check(
        work == 9 * c
        and busy == (6 + 7 * m if c else 0)
        and elapsed == wait + (11 + 7 * m if c else 0),
        "occupancy",
    )
    idle = 14 * elapsed - busy
    check(14 * wait <= idle and buffer <= wait, "storage")
    counts = dict(
        raw_in=a,
        produced=histogram["enqueue"],
        rejected=bad,
        consumed=c,
        good_discarded=0,
        recycled=0,
        stock_end=0,
        stock_peak=int(bool(stock)),
        meter_discarded=histogram["discard"],
        cx=histogram["CX"],
        mz=histogram["MZ"],
        s=histogram["S"],
        s_dag=histogram["S_DAG"],
    )
    costs = dict(
        factory_slots=factory,
        factory_position_slots=4 * factory,
        wait_slots=wait,
        buffer_state_slots=buffer,
        elapsed_slots=elapsed,
        data_site_slots=14 * elapsed,
        data_busy_site_slots=busy,
        data_idle_site_slots=idle,
        data_wait_site_slots=14 * wait,
        resource_site_slots=work,
    )
    return dict(counts=counts, costs=costs, inventory=stock, events=events)


def _tree(case, parent, gates, p, d, g):
    """Fork only after herald, then only after the measurement is available."""
    r, s = parent["ready"], parent["s"]
    remaining = F(*parent["p_s"])
    attempts = []
    events = []
    now = r
    for j in (1, 2):
        token = f"token:{j}"
        prepared = _add(events, "prepare", now, d, "factory", token)
        h = _add(events, "herald", prepared, 2, "factory", token)
        times = [j, now, prepared, h]
        success = attempts + [[*times, "S"]]
        prefix = events.copy()
        _add(prefix, "enqueue", h, 0, "buffer", token)
        c = max(g, h)
        t = _add(prefix, "issue", c, 0, "buffer", token)
        for name, u, v in gates["cx"]:
            t = _add(prefix, name, t, 2, f"q{u}", f"q{v}")
        measured = _add(prefix, "MZ", t, 3, "q15", "m")
        _add(prefix, "discard", measured, 0, "q15")
        available = _add(prefix, "feedback_wait", measured, 2, "m")
        for outcome in parent["outcomes"]:
            branch = prefix.copy()
            m = outcome["m"]
            end = available
            for name, u in gates["if_one" if m else "if_zero"]:
                end = _add(branch, name, end, 1, f"q{u}")
            _add(branch, "ready", end, 0, "data")
            yield dict(
                case=case,
                s=s,
                path="F" * (j - 1) + f"S{m}",
                mass=_ratio(remaining * p * F(*outcome["conditional"])),
                attempts=success,
                consume_at=c,
                measure_end=measured,
                m_ready=available,
                m=m,
                ready_or_abort=end,
                status="on_time" if end <= 168 else "late",
                data=["++", s, m],
                **_account(branch, success, r, m, d + 2),
            )
        now = _add(events, "reject", h, 0, token)
        attempts.append([*times, "F"])
        remaining *= 1 - p
    _add(events, "abort", now, 0, "data")
    yield dict(
        case=case,
        s=s,
        path="FF",
        mass=_ratio(remaining),
        attempts=attempts,
        consume_at=None,
        measure_end=None,
        m_ready=None,
        m=None,
        ready_or_abort=now,
        status="exhausted",
        data="unchanged",
        **_account(events, attempts, r, None, d + 2),
    )


def _summary(case, paths, p, tau, parents):
    def mass(rows):
        return sum((F(*row["mass"]) for row in rows), F())

    def means(name):
        return {
            k: sum(F(*r["mass"]) * r[name][k] for r in paths)
            for k in paths[0][name]
            if k != "stock_peak"
        }

    on, late, ff = (
        mass(r for r in paths if r["status"] == status)
        for status in ("on_time", "late", "exhausted")
    )
    check(on + late + ff == 1, "total_mass")
    conditional = []
    for parent in parents:
        rows = [r for r in paths if r["s"] == parent["s"]]
        ps = F(*parent["p_s"])
        check(mass(rows) == ps, "branch_mass")
        conditional.append(_ratio(mass(r for r in rows if r["status"] == "on_time") / ps))
    delivered = sorted(
        (r for r in paths if r["status"] != "exhausted"), key=lambda r: r["ready_or_abort"]
    )
    quantiles = [
        next(
            row["ready_or_abort"]
            for j, row in enumerate(delivered)
            if mass(delivered[: j + 1]) >= threshold * (1 - ff)
        )
        for threshold in (F(1, 2), F(19, 20), F(99, 100))
    ]
    q = 1 - p
    counts = means("counts")
    costs = means("costs")
    check(
        counts["raw_in"] == 1 + q
        and counts["rejected"] == q + q * q
        and counts["consumed"] == 1 - q * q == 1 - ff,
        "expected_counts",
    )
    wait = costs["wait_slots"]
    check(
        costs["buffer_state_slots"] == wait - tau * (1 + q)
        and costs["elapsed_slots"] == wait + F(29, 2) * (1 - ff),
        "expected_costs",
    )
    return dict(
        case=case,
        delivered=_ratio(1 - ff),
        on_time=_ratio(on),
        late=_ratio(late),
        exhausted=_ratio(ff),
        miss=_ratio(ff + late),
        meets_target=on >= F(7, 8),
        expected_counts={k: _ratio(v) for k, v in counts.items()},
        expected_costs={k: _ratio(v) for k, v in costs.items()},
        peaks=dict(
            factory=4,
            data=14,
            buffer=max(r["counts"]["stock_peak"] for r in paths),
            resource=max(r["counts"]["consumed"] for r in paths),
        ),
        ready_quantiles=quantiles,
        on_time_by_s=conditional,
    )


def replay(ideal, gates):
    parents = [r for r in ideal if r["input"] == "++"]
    paths = []
    summaries = []
    for case in cases():
        name = case["id"]
        p = F(*case["yield"]["value"])
        d, g = case["prepare"]["value"], case["open"]["value"]
        rows = [r for parent in parents for r in _tree(name, parent, gates, p, d, g)]
        summaries.append(_summary(name, rows, p, d + 2, parents))
        paths.extend(rows)
    return paths, summaries
