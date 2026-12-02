"""Physical site shifts, class partitions and independent sector comparisons."""
from collections import Counter
from dataclasses import asdict, replace

from benchmark_binomial_distance import require
from cyclic_quotient import physical_oracle as physical
from qeclang.analysis.cyclic_quotient.trellis import minimize_cyclic_coset
from qeclang.analysis.cyclic_quotient.trellis.check import check_cyclic_coset_minimum
from qeclang.analysis.distance import css_distance


def label(coords, d):
    return int(coords[0], 16) | (int(coords[1], 16) << d)


def coords(n, d):
    return [hex(n % (1 << d)), hex(n >> d)]


def shift(word, order):
    mask = (1 << order)-1
    def block(x):
        return ((x << 1) & mask) | (x >> (order-1))
    return block(word & mask) | (block(word >> order) << order)


def swap_reverse(word, order):
    return sum(1 << ((1-block)*order + (-i) % order) for site in physical.sites(word)
               for block, i in (divmod(site, order),))


def physical_orbit(space, start):
    """Follow a class by permuting actual qubits and solving for its label from the binary rows."""
    w = space.canonical_word(coords(start, space.d))
    orbit = [start]
    for _ in range(space.order):
        w = shift(w, space.order)
        syndrome, pair = space.decode(w)
        require(syndrome == 0, "physical site shift changed a closed word's syndrome")
        n = label(pair, space.d)
        if n == start:
            return tuple(orbit)
        require(n not in orbit, "translated class collided before closing")
        orbit.append(n)
    raise ValueError("physical orbit did not close after one cyclic period")


def partition(space):
    if space.d > 4:
        raise ValueError("complete external label enumeration permits at most 255 nonzero labels")
    visited, result = set(), {}
    for start in range(1, 1 << (2*space.d)):
        if start in visited:
            continue
        orbit = physical_orbit(space, start)
        require(start == min(orbit) and visited.isdisjoint(orbit), "physical class partition overlaps")
        visited.update(orbit)
        result[start] = orbit
    return result


def sector_duality(spaces):
    src, dst = spaces["x"], spaces["z"]
    require(all(swap_reverse(src.own[i], src.order) == dst.own[-i % src.order]
                and swap_reverse(src.opposite[i], src.order) == dst.opposite[-i % src.order] for i in range(src.order)),
            "block exchange and coordinate reversal did not swap both physical row spaces")
    if src.d > 4:
        return None
    labels = []
    for n in range(1, 1 << (2*src.d)):
        op = src.canonical_word(coords(n, src.d))
        moved = swap_reverse(op, src.order)
        syndrome, pair = dst.decode(moved)
        require(syndrome == 0 and op.bit_count() == moved.bit_count(), "physical duality did not preserve a logical")
        labels.append(label(pair, dst.d))
    require(set(labels) == set(range(1, 1 << (2*dst.d))), "physical duality did not permute all nonzero classes")
    return labels


def physical_distances(space, sector):
    """Enumerate every physical word by its solved class, then repeat native weight-layer search."""
    if space.order > 7:
        raise ValueError("full physical word census capped at 14 bits")
    minima = {}
    for w in range(1 << (2*space.order)):
        syndrome, pair = space.decode(w)
        if not syndrome:
            n = label(pair, space.d)
            minima[n] = min(minima.get(n, w.bit_count()), w.bit_count())
    d = min((v for n, v in minima.items() if n), default=None)
    native = css_distance(space.native, sector, max_weight=2*space.order, max_candidates=1 << (2*space.order))
    require(native.distance == d and native.status == ("exact" if d is not None else "no_logicals"),
            "native sector distance differs from the physical class census")
    return {"distance": d, "weights": minima, "native": asdict(native), "words": 1 << (2*space.order)}


def check_winner(result, space):
    winner = result["winner"]
    if winner is None:
        require(result["k"] == 0, "eligible source lacks baseline winner")
        return None
    pair, rho = winner["coordinates"], int(winner["boundary_multiplier"], 16)
    require(rho.bit_length() <= space.rank and any(int(x, 16) for x in pair), "invalid winner label/multiplier")
    word = space.canonical_word(pair) ^ physical.combine(space.own, rho)
    require(space.decode(word) == (0, pair) and word.bit_count() == winner["weight"] == result["upper_bound"]
            and not space.native.hz.contains(word), "reported winner is not a physical logical of the claimed weight")
    return hex(word)


def add_usage(out, usage):
    for k in ("algebra_steps", "transitions", "state_visits", "starts_completed"):
        out[k] += usage[k]
    out["peak_traceback_entries"] = max(out["peak_traceback_entries"], usage["traceback_entries"])


def remaining(policy, usage):
    base = policy.trellis
    return replace(base, quotient=replace(base.quotient, max_steps=min(base.quotient.max_steps,
                       policy.max_algebra_steps - usage["algebra_steps"])),
                   max_transitions=min(base.max_transitions, policy.max_transitions-usage["transitions"]),
                   max_state_visits=min(base.max_state_visits, policy.max_state_visits-usage["state_visits"]))


def individual_classes(lift, cert, space, policy):
    """Fresh one-sector comparison with common aggregate solver ceilings, no orbit reduction."""
    from qeclang.constructions.records import canonical_json
    producer, reader, answers = Counter(), Counter(), []
    retained = 0
    for n in range(1, 1 << (2*space.d)):
        require(n <= min(policy.max_orbits, policy.max_candidates), "individual comparison exceeds class ceiling")
        pair = coords(n, space.d)
        report = minimize_cyclic_coset(lift, cert, sector="z", coordinates=pair, limits=remaining(policy, producer))
        require(report["status"] in ("exact", "bounded"), "individual solve lacked an attainable winner")
        add_usage(producer, report["usage"])
        cost = len(canonical_json({k: v for k, v in report.items() if k != "chart_certificate"}))
        retained += cost
        require(retained <= policy.max_record_bytes, "individual compressed coset outputs exceeded the retention ceiling")
        review = check_cyclic_coset_minimum(lift, report, limits=remaining(policy, reader))
        require(review["status"] == "checked" and review["attainable"], "individual class evidence could not be verified")
        add_usage(reader, review["usage"])
        answers.append({"label": n, "coordinates": pair, "lower": review["lower_bound"], "upper": review["upper_bound"],
                        "minimum": review["minimum"], "boundary_multiplier": report["boundary_multiplier"]})
    return {"labels": answers, "producer": producer, "reader": reader, "coset_payload_bytes": retained}
