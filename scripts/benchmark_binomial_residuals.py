"""Verify residual classes against finite physical pairings and ideal-syndrome decoder recoveries."""
from collections import Counter
from dataclasses import asdict
from hashlib import sha256
from itertools import chain, product
import json
from pathlib import Path
from random import Random
from time import perf_counter_ns

from binomial import residual_oracle as oracle
from binomial.residual_controls import homologous_controls, large_controls
from binomial.residual_protocol import LIMITS, Observations, subject
from benchmark_binomial_distance import require
from qeclang.decoding import CSSBPDecoder
from qeclang.provenance import runtime_provenance


SCHEMA = "qeclang.binomial_residual_campaign.v1"
CASES = (("cyclic_joint", (2,), (1,), (1,), False, "joint"),
         ("product_joint", (2, 2), (1, 1), (1, 1), True, "joint"),
         ("cyclic_sectors", (5,), (1,), (2,), True, "sectors"),
         ("product_sectors", (2, 3), (1, 0), (0, 1), True, "sectors"))


def exhaustive(name, orders, p, q, shifted, mode):
    data = subject(orders, p, q, shifted)
    seen = Observations(data)
    n = data["oracle"]["code"].n
    size = 1 << n
    row = {"kind": "exhaustive", "name": name, "orders": orders, "p": p, "q": q, "translated": shifted, "mode": mode}
    if mode == "joint":
        inputs = product(range(size), repeat=2)
    else:
        inputs = chain(((w, 0) for w in range(size)), ((0, w) for w in range(1, size)))
    try:
        for i, (x, z) in enumerate(inputs):
            corr = (1 | (1 << (n-1)), 1) if i % 2 else None
            cx, cz = corr or (0, 0)
            seen.packed(x ^ cx, z ^ cz, corr, i)
        require(sum(seen.categories.values()) == (size*size if mode == "joint" else 2*size-1),
                "finite residual enumeration stopped early")
        row["status"] = "checked"
    except Exception as exc:
        row.update(status="error", reason=f"{type(exc).__name__}: {exc}"[:4096])
    return {**row, **seen.report()}


def memory(data, p, seed, *, refusal=False):
    code = data["oracle"]["code"]
    options = dict(max_iterations=0 if refusal else 20, fallback="osd0", max_osd_bits=0 if refusal else 24*49,
                   min_sum_scale=.8, damping=0., llr_clip=50., max_variables=48, max_checks=24, max_edges=96)
    decoder = CSSBPDecoder(code, 2*p/3, 2*p/3, **options)
    rng, stream, seen = Random(seed), sha256(), Observations(data)
    outcomes, sector_stops = Counter(), {"x": Counter(), "z": Counter()}
    row = {"kind": "memory", "p": p, "seed": seed, "refusal_control": refusal, "trials": 256,
           "decoder_options": options, "decoder": decoder.name, "component_prior": 2*p/3}
    try:
        for i in range(256):
            x = z = 0
            for site in range(code.n):
                if rng.random() < p:
                    label = rng.randrange(1, 4)
                    x |= (label & 1) << site
                    z |= (label >> 1) << site
            stream.update(x.to_bytes(6, "little") + z.to_bytes(6, "little"))
            sx, sz = code.hx.matvec(z), code.hz.matvec(x)
            decoded = decoder.decode(sx, sz)
            for s, d in (("x", decoded.x), ("z", decoded.z)):
                sector_stops[s][d.status] += 1
            if not decoded.success:
                outcomes["decoder_failure"] += 1
                row.setdefault("first_refusal", {"index": i, "error": oracle.pauli(x, z),
                               "x_status": decoded.x.status, "z_status": decoded.z.status})
                continue
            cx, cz = decoded.x.error, decoded.z.error
            require((code.hx.matvec(cz), code.hz.matvec(cx)) == (sx, sz), "accepted decoder correction has wrong syndrome")
            out, _ = seen.packed(x, z, (cx, cz), i, frame=True)
            outcomes["success" if out["classification"] == "stabilizer" else "logical_failure"] += 1
        row["status"] = "checked"
    except Exception as exc:
        row.update(status="error", reason=f"{type(exc).__name__}: {exc}"[:4096])
    return {**row, **seen.report(), "memory_outcomes": outcomes, "sector_terminations": sector_stops,
            "stream_sha256": stream.hexdigest()}


def empty_control(data):
    error = oracle.pauli(0, 0)
    seen = Observations(data)
    expected = oracle.physical_facts(data["oracle"], 0, 0, check_frame=True)
    for i in range(256):
        seen.check(error, None, expected, i)
    start = perf_counter_ns()
    for _ in range(256):
        require(data["oracle"]["native_frame"].residual_is_trivial(0, 0), "native empty frame failed")
    return {"kind": "empty_repeat", "status": "checked", "native_frame_ns": perf_counter_ns() - start, **seen.report()}


def main():
    root = Path(__file__).parent
    sources = ("benchmark_binomial_residuals.py", "binomial/residual_oracle.py", "binomial/residual_controls.py",
               "binomial/residual_protocol.py", "product_logical_oracle.py", "abelian_binomial_oracle.py",
               "benchmark_abelian_binomials.py", "benchmark_binomial_distance.py")

    def hashes():
        return {name: sha256((root/name).read_bytes()).hexdigest() for name in sources}
    scripts, runtime = hashes(), runtime_provenance()

    def emit(row):
        print(json.dumps({"schema": SCHEMA, "runtime": runtime, "scripts": scripts, **row}, allow_nan=False, sort_keys=True), flush=True)

    emit({"kind": "protocol", "exhaustive": CASES, "limits": asdict(LIMITS), "noise_trials_per_condition": 256,
          "physical_probabilities": [.04, .10], "noise_seeds": [104723, 130363], "empty_repeats": 256})
    failures = []
    for case in CASES:
        row = exhaustive(*case)
        emit(row)
        if row["status"] != "checked":
            failures.append(case[0])
    rectangle = subject((4, 6), (1, 0), (0, 1), False)
    streams = {}
    for prob, seed, refusal in ((.04, 104723, False), (.10, 130363, False), (.10, 130363, True)):
        row = memory(rectangle, prob, seed, refusal=refusal)
        emit(row)
        if row["status"] != "checked" or (refusal and streams.get(seed) != row["stream_sha256"]):
            failures.append(["memory", seed, refusal])
        streams[seed] = row["stream_sha256"]
    control_count = 0
    for factory in (homologous_controls, large_controls):
        try:
            for row in factory():
                emit(row)
                control_count += 1
        except Exception as exc:
            failures.append(factory.__name__)
            emit({"kind": "control_error", "case": factory.__name__, "reason": f"{type(exc).__name__}: {exc}"[:4096]})
    emit(empty_control(rectangle))
    stable = runtime == runtime_provenance() and scripts == hashes()
    valid = stable and not failures and control_count == 13
    emit({"kind": "summary", "failed": failures, "control_count": control_count, "source_stable": stable, "valid_campaign": valid})
    return 0 if valid else 2


if __name__ == "__main__":
    raise SystemExit(main())
