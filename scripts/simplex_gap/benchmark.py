"""Check the simplex–repetition price gap by finite oracles and sparse lowering."""
import argparse
from dataclasses import asdict
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter_ns

from qeclang.algebra.binary import set_bits
from qeclang.analysis.simplex_gap import classify_simplex_z, inspect_simplex_xor, simplex_gap, simplex_z_word
from qeclang.analysis.simplex_lines import check_simplex_lines
from qeclang.constructions import simplex_repetition
from qeclang.provenance import runtime_provenance
from .oracle import oracle


def _finite(m, b):
    expected = simplex_gap(m, b)
    result = oracle(m, b)
    for name in ("n", "k", "rank_x", "rank_z", "d_x", "d_z", "minimum_weight", "multiplicity",
                 "logical_classes", "parity_available", "line_count", "capacity", "price_ratio",
                 "obstruction_even_with_parity"):
        if result[name] != expected[name]:
            raise ArithmeticError(f"physical oracle disagrees on {name}")
    # Only combinations of rows at level zero can affect slice zero.
    # Each such projection is realized by selecting these rows alone.
    inputs = 1 << expected["seed"]["rank"]
    for mask in range(inputs):
        mix = inspect_simplex_xor(m, [j*b for j in set_bits(mask)], b)
        t = mix["size"]
        odd = mask.bit_count() % 2
        high, low = Fraction(*mix["ones_mass"]), Fraction(*mix["uniform_mass"])
        if (high+low != 1 or min(high, low) < 0 or t % 2 != odd or mix["uniform_weight"] != odd
                or (t and high + low*odd/t != Fraction(1, 3))):
            raise ArithmeticError("invalid single-check convex decomposition")
    return dict(oracle=result, projections=inputs)


def _materialize(m):
    facts = simplex_gap(m)
    start = perf_counter_ns()
    code = simplex_repetition(m)
    construction = perf_counter_ns() - start
    local = asdict(code.locality)
    if (local["n"] != facts["n"] or local["x_checks"] != facts["rank_x"]
            or local["z_checks"] != facts["rank_z"] or code.validation_work != facts["validation_work"]
            or local["x_nonzeros"] + local["z_nonzeros"] != facts["edges"]
            or max(local["max_check_weight"], local["max_qubit_degree"]) > 7):
        raise ArithmeticError("sparse lowering disagrees with the family profile")
    sample = simplex_z_word(m)
    z = bytearray(code.n)
    for j in sample["z"]:
        z[j] = 1
    received = code.hx.matvec_bits(z)
    if [i for i, flag in enumerate(received) if flag] != sample["sx"]:
        raise ArithmeticError("observed syndrome differs from the first-slice target")
    tested = [sample["z"], sorted(set(sample["z"]) ^ set(code.hz.rows[0]))]
    classes = [classify_simplex_z(m, word) for word in tested]
    if (classes[0]["weight"] != facts["minimum_weight"] or not classes[0]["global_minimum"]
            or any(v["label"] != sample["label"] for v in classes)):
        raise ArithmeticError("physical logical class mismatch")
    mx, mz = facts["rank_x"], facts["rank_z"]
    return dict(profile=facts, locality=local, construction_ns=construction,
                packed_lowering_bits=(mx+mz)*code.n + mx*mz, checked_words=classes)


def _lines(m):
    result = check_simplex_lines(m)
    facts = simplex_gap(m)
    if (result["lines"] != facts["line_count"] or result["seed_rank"] != facts["seed"]["rank"]
            or Fraction(result["total_price"], result["capacity"]) != Fraction(*facts["price_ratio"])
            or result["cc_load"] != 0 or result["vv_load"] != facts["capacity"]):
        raise ArithmeticError("explicit line combination differs from the predicted dual optimum")
    return result


def _provenance():
    sources = {p.name: sha256(p.read_bytes()).hexdigest() for p in sorted(Path(__file__).parent.glob("*.py"))}
    return dict(runtime=runtime_provenance(), sources=sources)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke", action="store_true", help="stop at m=3 in the oracle and m=4 in sparse checks")
    smoke = parser.parse_args(argv).smoke
    small = range(2, 4 if smoke else 5)
    explicit = range(2, 5 if smoke else 7)
    sparse = range(2, 5 if smoke else 10)
    symbolic = (16,) if smoke else (16, 32, 64, 256, 1024)
    start = _provenance()

    def emit(kind, **values):
        print(json.dumps(dict(schema="qeclang.simplex_gap_benchmark.v1", kind=kind, **values),
                         sort_keys=True, allow_nan=False), flush=True)

    try:
        emit("protocol", smoke=smoke, finite=list(small), lines=list(explicit),
             sparse=list(sparse), symbolic=symbolic, **start)
        for m in small:
            for b in (2, 3):
                emit("finite", **_finite(m, b))
        for m in explicit:
            emit("lines", result=_lines(m))
        for m in sparse:
            emit("sparse", **_materialize(m))
        for m in symbolic:
            facts = simplex_gap(m)
            if facts["n"] != (2**m-1)**2 - m*(2**(m-1)-1) or 3*facts["minimum_weight"] <= 2**m-1:
                raise ArithmeticError("symbolic shape or gap mismatch")
            emit("symbolic", profile=facts)
        if _provenance() != start:
            raise ArithmeticError("benchmark sources changed during validation")
        emit("summary", valid_campaign=True, oracle_cases=2*len(small), line_cases=len(explicit),
             materializations=len(sparse), symbolic_cases=len(symbolic))
        return 0
    except (ArithmeticError, TypeError, ValueError, OSError) as exc:
        emit("summary", valid_campaign=False, reason=str(exc)[:512])
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
