"""Exact forward replay for the positive Steane memory, after trace admission."""

from collections import defaultdict

from static_checks.contract import equal, require


def _mask(row):
    return sum(1 << q for q in row)


def _words(preparation):
    # A positive CSS state has uniform amplitudes on the X orbit of zero.
    words = {0}
    for x, z, sign in preparation:
        require(not sign and not (x and z), "positive_css")
        words |= {word ^ x for word in words}
    for _, z, _ in preparation:
        require(all((word & z).bit_count() % 2 == 0 for word in words), "initial_state")
    return words


def _apply(state, gate, sites, args):
    """Integer amplitudes indexed by physical bit string and recorded cell string.

    Each H suppresses the common factor 1/sqrt(2). Different measurement
    histories cannot interfere, even after moving the measured atom home.
    """
    a = 1 << sites[0]
    b = 1 << sites[1] if len(sites) == 2 else 0
    result = defaultdict(int)
    if gate == "R":
        # Reset is only used on fresh or deterministically measured ancillas.
        require(len({bool(bits & a) for bits, _ in state}) == 1, "reset_boundary")
    for (bits, record), amplitude in state.items():
        if gate == "H":
            result[bits & ~a, record] += amplitude
            result[bits | a, record] += -amplitude if bits & a else amplitude
            continue
        if gate == "CX":
            if bits & a:
                bits ^= b
        elif gate == "CZ":
            if bits & a and bits & b:
                amplitude = -amplitude
        elif gate == "MOVE":
            require(not bits & b, "occupied_destination")
            if bits & a:
                bits ^= a | b
        elif gate == "M":
            if bits & a:
                record |= 1 << args[0]
        elif gate == "R":
            bits &= ~a
        else:
            raise ValueError("unknown physical operation")
        result[bits, record] += amplitude
    require(len(result) <= 1024, "amplitudes", "budget_exhausted")
    return {key: v for key, v in result.items() if v}


def _physical(events, mobile):
    for gate, sites, args in events:
        if gate == "SWAP":
            for pair in (sites, sites[::-1], sites):
                yield "CX", pair, ()
        elif mobile and gate == "CX":
            yield "H", sites[1:], ()
            yield "CZ", sites, ()
            yield "H", sites[1:], ()
        else:
            yield gate, sites, args


def replay(source, plan, events, cells, mobile):
    """Reconstruct expected measurements and compare every possible output."""
    ir = source["ir"]
    basis = ir["metadata"]["basis"]
    t = ir["metadata"]["rounds"]
    require((ir["n_data"], ir["n_qubits"]) == (7, 13) and t in (1, 3), "steane")
    code, frame = source["source"]["code"], source["source"]["frame"]
    tail = 6 * t
    checks = code["h" + basis]
    logical = frame[basis + "_logicals"]
    det = [[i] if i < 6 else [i - 6, i] for i in range(tail)]
    offset = tail - (6 if basis == "x" else 3)
    det.extend([offset + i, *(tail + q for q in row)] for i, row in enumerate(checks))
    obs = [[tail + q for q in row] for row in logical]
    for key, rows in (("detectors", det), ("observables", obs)):
        equal(ir[key], rows, "source_parities")
        equal(plan[key], [[cells[i] for i in row] for row in rows], "writeback")
    equal(source["reference"]["parities"], [0] * (len(det) + len(obs)), "reference")

    start = plan["initial_map"]
    words = _words(ir["preparation"])
    dirty = _mask(start[7:])
    state = {(dirty | _mask(start[j] for j in range(7) if word >> j & 1), 0): 1 for word in words}
    norm = len(state)
    for g, sites, args in _physical(events, mobile):
        state = _apply(state, g, sites, args)
        if g == "H":
            norm *= 2

    # The terminal distribution is uniform on the simultaneous parity kernel.
    allowed = [
        w
        for w in range(128)
        if all((w & _mask(row)).bit_count() % 2 == 0 for row in checks + logical)
    ]
    mass = defaultdict(int)
    for (_, record), amplitude in state.items():
        require(not record & _mask(cells[:tail]), "ancilla_result")
        for row in plan["detectors"] + plan["observables"]:
            require((record & _mask(row)).bit_count() % 2 == 0, "ideal_parity")
        word = _mask(j for j, c in enumerate(cells[tail:]) if record >> c & 1)
        mass[word] += amplitude**2
    require(
        sorted(mass) == allowed and all(m * len(allowed) == norm for m in mass.values()),
        "terminal_distribution",
    )
    return dict(
        ancilla_results=tail,
        detectors=len(det),
        observables=len(obs),
        terminal_words=allowed,
        uniform_denominator=len(allowed),
        flips=0,
    )
