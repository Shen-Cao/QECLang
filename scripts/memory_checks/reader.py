"""Checkout-local offline checks of ordered memory packets. No Stim import."""

from dataclasses import asdict
from hashlib import sha256

from qeclang.algebra.binary import set_bits
from qeclang.analysis.frame_io import import_logical_frame
from qeclang.analysis.logicals import css_logicals
from qeclang.circuits.stim_backend import StimLimits
from qeclang.codes import SparseCSSCode
from qeclang.constructions.records import from_dict
from qeclang.io import to_dict
from qeclang.workflow.json_input import canonical_json, loads_json
from rate_optimum import e2_reader, e2_record

from .events import check_events
from .packet import (
    BUDGET,
    CHANNELS,
    LIMITS,
    MANIFESTS,
    SCHEMA,
    STIM,
    STRICT,
    digest,
    equal,
    fields,
    manifest,
    request,
    require,
    small,
)


def _binding(case, source):
    if case in MANIFESTS:
        wire = canonical_json(source).encode("ascii")
        e2_reader.inspect(manifest(case), wire, max_halves=0)
        body = source["body"]
        checks, frame, reduced = body["checks"], body["frame"], body["rref"]
        code = from_dict(body["manifest"]).lower(max_bits=19845, max_blocks=4, max_sites=126)
        for s in "xz":
            equal(to_dict(code)["h" + s], checks[s], "wrong retained rows")
    else:
        fields(source, "code frame", "invalid example")
        code = small(case)
        data = to_dict(code)
        equal(source["code"], data, "wrong small presentation")
        checks = {"x": data["hx"], "z": data["hz"]}
        reduced = {
            s: [list(set_bits(r)) for r in h.row_basis().rows]
            for s, h in (("x", code.hx), ("z", code.hz))
        }
        frame = source["frame"]
        import_logical_frame(SparseCSSCode.from_packed(code), frame, **e2_record.FRAME_LIMITS)
    # Frame import checks the math. This additional comparison fixes the identity
    # and order of the representatives selected by css_memory.v1.
    default = css_logicals(code)
    for s in "xz":
        equal(
            frame[s + "_logicals"],
            [list(set_bits(w)) for w in getattr(default, s)],
            "logical frame order differs from builder",
        )
    return to_dict(code), checks, reduced, frame


def _schedule(n, checks, noise):
    """Expected operations of one round, including the two opposite CX orientations."""
    ops = []

    def gate(name, *targets, channel=None):
        p = noise[channel] if channel else None
        if p != 0:
            ops.append(dict(name=name, targets=targets, probability=p))

    for q in range(n):
        gate("DEPOLARIZE1", q, channel="data_depolarization")

    def hadamard(q):
        gate("H", q)
        gate("DEPOLARIZE1", q, channel="one_qubit_depolarization")

    a = n
    for s in "xz":
        for row in checks[s]:
            gate("R", a)
            gate("X_ERROR", a, channel="reset_flip")
            if s == "x":
                hadamard(a)
            for site in row:
                edge = (site, a) if s == "z" else (a, site)
                gate("CX", *edge)
                gate("DEPOLARIZE2", *edge, channel="two_qubit_depolarization")
            if s == "x":
                hadamard(a)
            gate("X_ERROR", a, channel="measurement_flip")
            gate("M", a)
            a += 1
    gate("TICK")
    return ops


def _boundary(spec, ir, data, checks, reduced, frame):
    n = data["n"]
    basis, t, noise = spec["basis"], spec["rounds"], spec["noise"]
    mx, mz = map(len, (checks["x"], checks["z"]))
    m = mx + mz
    logicals = frame[basis + "_logicals"]
    k = len(logicals)
    end = m * t
    start = 0 if basis == "x" else mx
    detectors = [[j] for j in range(m)] + [[j - m, j] for j in range(m, end)]

    def final(row):
        return [end + j for j in row]

    detectors.extend([end - m + start + j, *final(row)] for j, row in enumerate(checks[basis]))
    observables = [final(row) for row in logicals]
    fields(
        ir,
        "schema n_qubits n_data preparation operations detectors observables metadata",
        "invalid IR fields",
    )
    equal(ir["schema"], "qeclang.circuit.v1", "wrong IR version")
    equal([ir["n_data"], ir["n_qubits"]], [n, n + m], "wrong IR dimensions")
    equal(ir["detectors"], detectors, "detector boundary mismatch")
    equal(ir["observables"], observables, "logical readout mismatch")

    def generator(row, s):
        word = sum(1 << j for j in row)
        return [word, 0, 0] if s == "x" else [0, word, 0]

    prep = [generator(row, s) for s in "xz" for row in reduced[s]]
    prep.extend(generator(row, basis) for row in logicals)
    equal(ir["preparation"], prep, "wrong initial state")
    metadata = dict(
        basis=basis,
        rounds=t,
        code_fingerprint=digest(data),
        code_name=data["name"],
        noise=[[key, noise[key]] for key in CHANNELS],
        preparation_semantics="ideal full stabilizer state; no encoder circuit",
        builder="css_memory.v1",
    )
    equal(ir["metadata"], metadata, "IR metadata mismatch")
    ops = _schedule(n, checks, noise) * t
    for q in range(n):
        ops.append(
            dict(
                name="Z_ERROR" if basis == "x" else "X_ERROR",
                targets=[q],
                probability=noise["measurement_flip"],
            )
        )
        ops.append(dict(name="MX" if basis == "x" else "M", targets=[q], probability=None))
    equal(ir["operations"], ops, "gate or noise placement mismatch")
    cx = sum(len(row) for s in "xz" for row in checks[s])
    per_round = 15 * cx + 3 * (2 * mx + n * int(noise["data_depolarization"] > 0)) + 2 * m
    terms = t * per_round + n
    dimensions = dict(
        n_qubits=n + m,
        measurements=end + n,
        detectors=end + len(checks[basis]),
        observables=k,
        fault_terms_bound=terms,
    )
    return dimensions, dict(cx=cx, h=2 * mx, resets=m, ancilla_readout=m)


def _preparation(lines, ir):
    """Conjugate all requested positive generators back to the initial zero state."""
    n = ir["n_data"]
    x, z = [0] * n, [0] * n
    for i, (a, b, _) in enumerate(ir["preparation"]):
        for j in set_bits(a):
            x[j] |= 1 << i
        for j in set_bits(b):
            z[j] |= 1 << i
    sign = total = 0
    for line in reversed(lines):
        require(len(line) <= 200000 and line.count(" ") + total <= 40000, "preparation budget")
        name, *args = line.split(" ")
        require(name in ("H", "CX") and args, "unsupported preparation")
        require(
            all(1 <= len(v) <= 3 and v.isascii() and v.isdecimal() and int(v) < n for v in args),
            "invalid preparation target",
        )
        targets = list(map(int, args))
        total += len(args)
        if name == "H":
            for q in reversed(targets):
                sign ^= x[q] & z[q]
                x[q], z[q] = z[q], x[q]
        else:
            require(len(args) % 2 == 0, "invalid preparation pair")
            for j in range(len(args) - 2, -1, -2):
                c, t = targets[j : j + 2]
                require(c != t, "invalid preparation pair")
                x[t] ^= x[c]
                z[c] ^= z[t]
    require(not any(x) and not sign, "Stim preparation does not fix initial generators")
    return total


def _compiled(text, ir, dims):
    require(
        type(text) is str and len(text) <= 1_500_000 and text.count("\n") < 45000,
        "Stim text budget",
    )
    lines = text.split("\n")
    reset = "R " + " ".join(map(str, range(ir["n_qubits"])))
    require(lines[0] == reset, "missing initial reset")
    tail = []
    targets = ir["n_qubits"]
    for op in ir["operations"]:
        name = op["name"]
        if op["probability"] is not None:
            name += "(0.001)"
        suffix = "".join(f" {i}" for i in op["targets"])
        targets += len(op["targets"])
        if tail and name.startswith("DEPOLARIZE1") and tail[-1].startswith(name + " "):
            tail[-1] += suffix
        else:
            tail.append(name + suffix)
    count = dims["measurements"]
    for key in ("detectors", "observables"):
        for i, row in enumerate(ir[key]):
            name = "DETECTOR" if key == "detectors" else f"OBSERVABLE_INCLUDE({i})"
            tail.append(name + "".join(f" rec[{j - count}]" for j in row))
            targets += len(row)
    require(lines[-len(tail) :] == tail, "Stim extraction or record references mismatch")
    prep = _preparation(lines[1 : -len(tail)], ir)
    return dict(
        preparation_targets=prep,
        compiled_targets=targets + prep,
        source_fingerprint=digest(ir),
        circuit_sha256=sha256(text.encode()).hexdigest(),
        stim_version=STIM,
        limits=asdict(StimLimits()),
        metadata=ir["metadata"],
        preparation="ideal known stabilizer state via elimination",
        preparation_graph_constrained=False,
        **dims,
    )


def _reference(body, dims):
    ref = body["reference"]
    fields(ref, "measurements parities flips columns", "invalid reference")
    bits = ref["measurements"]
    require(
        type(bits) is list
        and len(bits) == dims["measurements"]
        and all(type(b) is int and b in (0, 1) for b in bits),
        "invalid reference bits",
    )
    ir = body["ir"]
    parity = [sum(bits[i] for i in row) % 2 for row in ir["detectors"] + ir["observables"]]
    equal(ref["parities"], parity, "incorrect reference parity")
    require(not any(parity), "nonzero known-state parity")
    equal(ref["flips"], [0] * len(parity), "reference converter flip")
    columns = [[] for _ in bits]
    for out, row in enumerate(ir["detectors"] + ir["observables"]):
        for i in row:
            columns[i].append(out)
    equal(ref["columns"], columns, "measurement event column mismatch")
    # Pinned raw reference convention for these positive CSS preparations.
    # Random ideal final measurements need only satisfy the parity equations.
    require(not any(bits), "unexpected raw Stim reference")
    equal(body["ideal"], dict(seed=17, flips=["0" * len(parity)] * 32), "reported ideal flips")


def inspect(wire, case, basis, rounds, *, no_storage=False):
    spec = request(case, basis, rounds, no_storage)
    require(type(wire) is bytes, "expected immutable packet bytes")
    envelope = loads_json(wire, limits=LIMITS)
    require(wire == canonical_json(envelope).encode("ascii"), "noncanonical packet")
    fields(envelope, "schema body sha256", "invalid envelope")
    equal(envelope["schema"], SCHEMA, "invalid E4 schema")
    body = envelope["body"]
    equal(envelope["sha256"], digest(dict(schema=SCHEMA, body=body)), "packet digest mismatch")
    fields(
        body, "request source ir stim summary strict dem_work model reference ideal", "invalid body"
    )
    equal(body["request"], spec, "request mismatch")
    equal(body["strict"], STRICT, "strict options mismatch")
    data, checks, reduced, frame = _binding(case, body["source"])
    ir = body["ir"]
    dims, gates = _boundary(spec, ir, data, checks, reduced, frame)
    work = dims["fault_terms_bound"] * (dims["detectors"] + dims["observables"])
    equal(body["dem_work"], work, "incorrect DEM work")
    summary = _compiled(body["stim"], ir, dims)
    equal(body["summary"], summary, "compilation metadata mismatch")
    _reference(body, dims)
    if work > BUDGET:
        equal(
            body["model"],
            dict(
                status="budget_exhausted",
                reason="native detector analysis exceeds max_detector_model_work",
            ),
            "expected DEM refusal",
        )
        graph = None
    else:
        graph = check_events(ir, body["model"], dims["measurements"], dims["fault_terms_bound"])
    return dict(
        status="checked",
        request=spec,
        packet=envelope["sha256"],
        dimensions=dims,
        source=digest(body["source"]),
        logical_frame=digest(frame),
        per_round=gates,
        dem_work=work,
        dem_admission="budget_exhausted" if work > BUDGET else "within_budget",
        limit=BUDGET,
        graph=graph,
        reference_ones=sum(body["reference"]["measurements"]),
        parity_ones=sum(body["reference"]["parities"]),
        reported=dict(stim=STIM, ideal_shots=32, dem=body["model"]["status"]),
    )
