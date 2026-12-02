"""Per-source cross-checks between polynomial receipts and labeled physical binary spaces."""
from collections import Counter
from hashlib import sha256
from time import perf_counter_ns

from benchmark_binomial_distance import require
from cyclic_quotient import physical_oracle as physical
from qeclang.analysis.certificates import LogicalWitness, verify_css_logical
from qeclang.analysis.cyclic_quotient import (
    CyclicQuotientLimits, certify_cyclic_quotient, check_cyclic_quotient, synthesize_cyclic_logical,
)
from qeclang.analysis.cyclic_quotient.logical_check import check_cyclic_logical
from qeclang.analysis.cyclic_quotient.residual import classify_cyclic_residual, check_cyclic_residual
from qeclang.constructions.records import canonical_json, fingerprint
from qeclang.experiments.study import _candidate

LIMITS = CyclicQuotientLimits(max_order=4096, max_terms=100_000, max_steps=10_000_000,
                             max_input_sites=100_000, max_output_sites=100_000)


def pauli(x=0, z=0):
    return {"schema": "qeclang.sparse_pauli.v1", "x": list(physical.sites(x)), "z": list(physical.sites(z))}


def timed(row, name, fn, *args, **kwargs):
    start = perf_counter_ns()
    try:
        return fn(*args, **kwargs)
    finally:
        row["nanoseconds"][name] += perf_counter_ns()-start


def setup(row, order, a, b, *, expand):
    lift = _candidate(a, b, order)
    chart = row["producer"] = timed(row, "chart_producer", certify_cyclic_quotient, lift, limits=LIMITS)
    require(chart["status"] == "certified", "cyclic quotient producer: " + str(chart["reason"]))
    cert = chart["certificate"]
    review = row["reader"] = timed(row, "chart_reader", check_cyclic_quotient, lift, cert, limits=LIMITS)
    require(review["status"] == "checked" and review["source"] == chart["source"] == fingerprint(lift),
            "cyclic quotient chart not independently admitted")
    sectors = None
    if expand:
        start = perf_counter_ns()
        code = lift.lower(max_sites=900, max_bits=1_100_000, max_blocks=4)
        hx, hz = physical.literal_rows(order, a, b)
        require((code.hx.rows, code.hz.rows) == (hx, hz), "native lowering disagrees with literal physical rows")
        ranks = code.hx.rank(), code.hz.rank()
        row["nanoseconds"]["packed_lowering_and_rank"] = perf_counter_ns()-start
        require((review["rank_x"], review["rank_z"]) == ranks and review["k"] == 2*order-sum(ranks),
                "native physical ranks differ from quotient certificate")
        start = perf_counter_ns()
        sectors = {s: physical.Sector(order, same, other, cert["sectors"][s], code) for s, same, other in
                   (("x", hx, hz), ("z", hz, hx))}
        require((sectors["x"].rank, sectors["z"].rank) == ranks
                and all(2*sec.d == review["k"] for sec in sectors.values()), "labeled physical ranks or dimensions differ")
        row["nanoseconds"]["physical_coordinate_setup"] = perf_counter_ns()-start
    return lift, cert, sectors


def residual(row, lift, cert, sectors, x, z, *, corr=None):
    cx, cz = corr or (0, 0)
    result = timed(row, "residual_producer", classify_cyclic_residual, lift, cert, pauli(x, z),
                   correction=None if corr is None else pauli(cx, cz), limits=LIMITS)
    require(result["status"] == "checked", "residual producer: " + str(result["reason"]))
    audit = timed(row, "residual_reader", check_cyclic_residual, lift, result, limits=LIMITS)
    require(audit["status"] == "checked", "residual inspection: " + str(audit["reason"]))
    work = row.setdefault("steps", Counter())
    work["residual_producer"] += result["steps"]
    work["residual_reader"] += audit["steps"]
    start = perf_counter_ns()
    words = {"x": x ^ cx, "z": z ^ cz}
    sz, qx = sectors["x"].decode(words["x"])
    sx, qz = sectors["z"].decode(words["z"])
    coords = None if sx or sz else {"x": qx, "z": qz}
    category = "detectable" if coords is None else (
        "logical" if any(int(bit, 16) for v in coords.values() for bit in v) else "stabilizer")
    expected = {"classification": category, "coordinates": coords, "weight": (words["x"] | words["z"]).bit_count(),
                "syndrome": {"x_checks": list(physical.sites(sx)), "z_checks": list(physical.sites(sz))}}
    require(all(result[k] == v for k, v in expected.items()), "quotient receipt differs from physical labeled elimination")
    if coords is None:
        require(result["stabilizer_multipliers"] is None, "nonzero syndrome retained a boundary representative")
    else:
        for s in ("x", "z"):
            native = sectors[s].native.hx if s == "x" else sectors[s].native.hz
            require(native.contains(words[s]) == (coords[s] == ["0x0", "0x0"])
                    and native.contains(words[s] ^ sectors[s].canonical_word(coords[s])),
                    "native stabilizer membership disagrees with the returned physical equivalence class")
            require(sectors[s].check_boundary(words[s], coords[s], result["stabilizer_multipliers"][s]),
                    "recorded stabilizer multiplier does not reconstruct the original physical word")
    row["nanoseconds"]["physical_residual_check"] += perf_counter_ns()-start
    return result, audit


def synthesis(row, lift, cert, sector, space, label):
    mask = (1 << space.d)-1
    coords = [hex(label & mask), hex(label >> space.d)]
    result = timed(row, "logical_producer", synthesize_cyclic_logical, lift, cert, sector=sector,
                   coordinates=coords, limits=LIMITS)
    kind = "logical" if label else "zero_class"
    require(result["status"] == kind, "synthesis: " + str(result["reason"]))
    check = timed(row, "logical_reader", check_cyclic_logical, lift, result, limits=LIMITS)
    require(check["status"] == "checked", "logical inspection: " + str(check["reason"]))
    work = row.setdefault("steps", Counter())
    work["logical_producer"] += result["steps"]
    work["logical_reader"] += check["steps"]
    w = physical.pack(result["operator"], 2*space.order)
    syndrome, observed = space.decode(w)
    require(syndrome == 0 and observed == coords and w == space.canonical_word(coords),
            "synthesis differs from independently assembled physical coordinate representatives")
    if label:
        dual = physical.pack(result["dual"], 2*space.order)
        require(w.bit_count() == result["weight"] and dual.bit_count() == result["dual_weight"]
                and (w & dual).bit_count() % 2 == 1 and all(not (dual & h).bit_count() % 2 for h in space.own),
                "synthesized dual failed actual physical pairing or syndrome")
        require(verify_css_logical(space.native, LogicalWitness(sector, w, dual, w.bit_count())),
                "native CSS verifier rejected the exported logical pairing")
    return result, check


def finite(name, order, a, b, *, paper=None):
    row = {"kind": "source", "case": name, "order": order, "a": a, "b": b, "nanoseconds": Counter(),
           "status": "error", "residuals": Counter(), "syntheses": Counter(), "examples": {}}
    signature = sha256()
    try:
        lift, cert, sectors = setup(row, order, a, b, expand=True)
        if paper is not None:
            from cyclic_quotient.publications import audit_paper
            audit_paper(row, lift, sectors, paper)
        for s, space in sectors.items():
            if paper is None:
                words = range(1 << (2*order))
                labels = range(1 << (2*space.d))
            else:
                words = (0, 1, space.own[0], space.own[-1] ^ space.own[0])
                top = 1 << (space.d-1)
                labels = (1, 1 << space.d, top | (1 << space.d), (1 << (2*space.d))-1)
            for word in words:
                row["at"] = [s, hex(word)]
                record, review = residual(row, lift, cert, sectors, word if s == "x" else 0, word if s == "z" else 0)
                tag = record["classification"]
                row["residuals"][tag] += 1
                if tag not in row["examples"]:
                    row["examples"][tag] = {"receipt": record, "inspection": review}
                signature.update((canonical_json([s, hex(word), record["syndrome"], record["coordinates"],
                                                  record["stabilizer_multipliers"]])+"\n").encode("ascii"))
            for label in labels:
                row["at"] = [s, "synthesis", hex(label)]
                record, review = synthesis(row, lift, cert, s, space, label)
                row["syntheses"][record["status"]] += 1
                if paper is not None:
                    row.setdefault("logical_samples", []).append({"receipt": record, "inspection": review})
                signature.update((canonical_json([s, hex(label), record["operator"], record["dual"]])+"\n").encode("ascii"))
        row.update(status="checked", observation_sha256=signature.hexdigest())
        row.pop("at")
    except Exception as exc:
        row["error"] = {"type": type(exc).__name__, "reason": str(exc)[:4096]}
    return row
