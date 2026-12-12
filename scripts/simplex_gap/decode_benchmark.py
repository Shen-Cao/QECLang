"""Validate exact and bounded structured decodes against physical checks."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from random import Random
from time import perf_counter_ns

from qeclang.constructions import simplex_repetition
from qeclang.decoding.simplex import decode_simplex_product
from qeclang.workflow.json_input import canonical_json
from .benchmark import _provenance
from .projection_oracle import oracle


def _verify(code, syndrome, report):
    sites = report["correction"]
    if sorted(set(sites)) != sites or any(i < 0 or i >= code.n for i in sites):
        raise ValueError("invalid correction support")
    z = bytearray(code.n)
    for i in sites:
        z[i] = 1
    observed = [i for i, bit in enumerate(code.hx.matvec_bits(z)) if bit]
    if observed != syndrome or len(sites) != report["upper_bound"]:
        raise ValueError("reported syndrome or physical weight disagrees with sparse lowering")


def _large(m, b, seed, samples):
    code = simplex_repetition(m, b)
    rng = Random(seed)
    r = code.hx.nrows//b
    checks = list(range(0, r*b, b))
    inputs = [("first_slice", checks)]
    inputs += [("single", [i*b+j for i in range(r) if rng.getrandbits(1)])
               for j in [rng.randrange(b) for _ in range(samples)]]
    inputs += [("mixed", sorted(rng.sample(range(r*b), min(12, r*b))))
               for _ in range(samples)]
    counts, digest, rows = Counter(), sha256(), []
    for mode, syndrome in inputs:
        start = perf_counter_ns()
        result = decode_simplex_product(m, syndrome, b)
        elapsed = perf_counter_ns()-start
        _verify(code, syndrome, result)
        if mode == "first_slice" and (result["multiplicity"] != (1 << m)-1
                                      or result["minimum_weight"] != (1 << (m-1))-1):
            raise ValueError("distinguished syndrome result differs from the family prediction")
        if mode != "mixed" and (result["status"] != "exact" or not result["multiplicity"]):
            raise ValueError("a single-slice syndrome was left open")
        counts[result["status"]] += 1
        digest.update((canonical_json([syndrome, result])+"\n").encode("ascii"))
        rows.append(dict(mode=mode, elapsed_ns=elapsed, syndrome_weight=len(syndrome),
                         **{k: result[k] for k in ("status", "lower_bound", "upper_bound", "method",
                                                   "multiplicity", "walsh_work", "transforms")}))
    return dict(m=m, length=b, n=code.n, seed=seed, results=counts, observations=rows,
                stream_sha256=digest.hexdigest())


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke", action="store_true", help="only two tiny oracles and one physical example")
    args = parser.parse_args(argv)
    small = [(2, 2), (2, 3)] if args.smoke else [(2, 2), (2, 3), (2, 4), (3, 2)]
    shapes = [(4, 8)] if args.smoke else [(4, 8), (6, 32), (9, 256), (16, 2)]
    samples = 1 if args.smoke else 3
    start = _provenance()

    def emit(kind, **data):
        print(json.dumps({"schema": "qeclang.simplex_decode_benchmark.v1", "kind": kind, **data},
                         sort_keys=True, allow_nan=False), flush=True)

    try:
        emit("protocol", small=small, shapes=shapes, smoke=args.smoke, samples=samples, **start)
        for m, b in small:
            emit("oracle", result=oracle(m, b))
        for i, (m, b) in enumerate(shapes):
            emit("physical", **_large(m, b, 79_021+i, samples))
        if start != _provenance():
            raise ArithmeticError("sources changed during benchmark")
        emit("summary", valid_campaign=True, oracle_cases=len(small), verified_words=len(shapes)*(2*samples+1))
        return 0
    except (ValueError, ArithmeticError, TypeError, OSError) as exc:
        emit("summary", valid_campaign=False, reason=str(exc)[:512])
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
