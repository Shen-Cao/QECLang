"""Compare finite-abelian binomial distance certificates with physical and subgroup oracles."""
from collections import Counter
from copy import deepcopy
from dataclasses import asdict, replace
from hashlib import sha256
from itertools import product
import json
from math import prod
from pathlib import Path
from unittest.mock import patch

import abelian_binomial_oracle as oracle
from benchmark_binomial_distance import CLAIMS, forbid_physical_lowering, require, timed
from qeclang.analysis import binomial_index
from qeclang.analysis.binomial_distance import BinomialLimits, PRODUCT_SCHEMA, certify_binomial_distance, check_binomial_distance
from qeclang.analysis.binomial_logicals import certify_binomial_logical
from qeclang.constructions import LiftedProduct
from qeclang.constructions.records import canonical_json, fingerprint
from qeclang.experiments.study import _candidate
from qeclang.provenance import runtime_provenance
from qeclang.symbolic import GroupAlgebraElement, GroupAlgebraMatrix

SCHEMA = "qeclang.abelian_binomial_campaign.v1"
LIMITS = BinomialLimits(max_integer_bits=4096, max_steps=100_000, max_factors=16)
GROUPS = ((2, 2), (2, 3), (2, 4), (3, 3), (2, 2, 2))
EXAMPLES = (
    ("rect_3x5", (3, 5), (1, 0), (0, 1)),
    ("rect_4x6", (4, 6), (1, 0), (0, 1)),
    ("shear", (4, 4), (1, 1), (0, 1)),
    ("diagonal", (4, 4), (1, 1), (1, 1)),
    ("overlap", (4, 4), (1, 1), (1, 3)),
    ("nonunits", (4, 6), (2, 0), (0, 3)),
    ("rank_three", (2, 3, 4), (1, 1, 0), (1, 0, 2)),
    ("hidden_rank_four", (2, 2, 2, 2), (1, 0, 1, 0), (0, 1, 0, 1)),
    ("redundant_factors", (1, 3, 1, 5), (0, 1, 0, 0), (0, 0, 0, 1)),
)


def supports(orders, p, q, translated):
    zero = (0,) * len(orders)
    a = tuple((i+1) % n for i, n in enumerate(orders)) if translated else zero
    b = tuple((-i-1) % n for i, n in enumerate(orders)) if translated else zero
    return (a, oracle.add(a, p, orders)), (b, oracle.add(b, q, orders))


def construction(orders, a, b):
    def matrix(s):
        return GroupAlgebraMatrix(((GroupAlgebraElement.from_terms(orders, s),),), 1, orders)
    return LiftedProduct(matrix(a), matrix(b))


def specimens():
    for orders in GROUPS:
        nonzero = [s for s in product(*(range(n) for n in orders)) if any(s)]
        for p, q in product(nonzero, repeat=2):
            for translated in (False, True):
                yield "finite_grid", "shifted" if translated else "zero", orders, p, q, translated, None
    for name, orders, p, q in EXAMPLES:
        yield "geometry", name, orders, p, q, True, None
    for orders, p, q in (((13, 1), (1, 0), (5, 0)), ((1, 18, 1), (0, 4, 0), (0, 6, 0))):
        yield "cyclic_embedding", "singleton_factors", orders, p, q, True, None
    m, n, h = 2**511 + 1, 2**255 + 1, 2**1023 + 1
    t = 2**127 + 1
    for name, orders, p, q, components, distance in (
        ("rectangle", (m, n), (1, 0), (0, 1), 1, n),
        ("unimodular_shear", (m, m), (1, 1), (1, 2), 1, m),
        ("hidden_factor", (m, n, h), (1, 0, 0), (0, 1, 0), h, n),
        ("diagonal_16", (t,)*16, (1,)*16, (1,)*16, t**15, 2)):
        yield "large", name, orders, p, q, True, {"components": components, "distance": distance}


def measure_reader(row, lift, cert):
    counters = {"replacement_minors_visited": 0, "zero_minors": 0, "minor_gcd_steps": 0}
    native_gcd = binomial_index.gcd_pair

    def counted_gcd(a, minor, work):
        counters["replacement_minors_visited"] += 1
        counters["zero_minors"] += minor == 0
        before = work.steps
        result = native_gcd(a, minor, work)
        counters["minor_gcd_steps"] += work.steps - before
        return result

    with patch.object(binomial_index, "gcd_pair", counted_gcd):
        result = timed(row, "reader", check_binomial_distance, lift, cert, limits=LIMITS)
    r = len(lift.a.orders)
    counters["replacement_minor_ceiling"] = 2*r + r*(r-1)//2
    row["minor_work"] = counters
    return result


def observe(group, name, orders, p, q, translated, analytic):
    a, b = supports(orders, p, q, translated)
    row = {"kind": "case", "group": group, "case": name, "orders": orders, "p": p, "q": q,
           "a": a, "b": b, "volume_bits": prod(orders).bit_length(), "status": "error"}
    try:
        lift = construction(orders, a, b)
        with forbid_physical_lowering():
            parent = row["producer"] = timed(row, "producer", certify_binomial_distance, lift, limits=LIMITS)
            require(parent["status"] == "exact", "producer: " + str(parent["reason"]))
            cert = parent["certificate"]
            check = row["reader"] = measure_reader(row, lift, cert)
        require(check["status"] == "checked" and cert["schema"] == PRODUCT_SCHEMA
                and cert["source"] == check["source"] == fingerprint(lift)
                and all(parent[key] == check[key] == cert["claim"][key] for key in CLAIMS),
                "symbolic producer and reader differ on the declared product coordinates")
        row["certificate_bytes"] = len(canonical_json(cert))
        row["max_basis_coordinate_bits"] = max(v.bit_length() for u in cert["basis"] for v in u)
        if analytic is not None:
            row["analytic"] = analytic
            components, d = analytic["components"], analytic["distance"]
            require(check["n"] == 2*prod(orders) and check["k"] == 2*components
                    and check["rank_x"] == check["rank_z"] == prod(orders)-components
                    and check["d_x"] == check["d_z"] == check["distance"] == d,
                    "analytic component count or sector distance differs")
            row["status"] = "checked"
            return row
        rows = oracle.literal_rows(orders, a, b)
        code = timed(row, "native_lowering", lift.lower, max_sites=48, max_bits=100_000, max_blocks=4)
        require((code.hx.rows, code.hz.rows) == rows, "native ordered checks differ from literal coordinates")
        ref = row["physical"] = timed(row, "physical_oracle", oracle.physical_reference, orders, a, b, rows)
        require(ref["k"] == check["k"] == 2*ref["components"] and ref["n"] == check["n"],
                "traversed subgroup index or literal physical dimension differs")
        for sector, part in ref["sectors"].items():
            require(check["rank_" + sector] == part["rank"] and part["lower"] <= check["d_" + sector] <= part["upper"],
                    "literal rank or physical distance interval contradicts the product certificate")
        if group == "finite_grid":
            require(all(s["status"] == "exact" for s in ref["sectors"].values()), "small physical census incomplete")
        if group == "cyclic_embedding":
            i = next(j for j, v in enumerate(orders) if v != 1)
            cyclic = _candidate([t[i] for t in a], [t[i] for t in b], orders[i])
            previous = row["cyclic"] = certify_binomial_distance(cyclic)
            native = cyclic.lower(max_sites=48, max_bits=100_000, max_blocks=4)
            require((native.hx.rows, native.hz.rows) == rows and all(previous[k] == check[k] for k in CLAIMS)
                    and previous["certificate"]["schema"] != cert["schema"], "cyclic embedding failed to commute")
        row["status"] = "checked"
    except Exception as exc:
        row["error"] = {"type": type(exc).__name__, "reason": str(exc)[:4096]}
    return row


def controls():
    orders, p, q = (4, 4), (1, 1), (1, 3)
    a, b = supports(orders, p, q, False)
    lift = construction(orders, a, b)
    base = certify_binomial_distance(lift)["certificate"]
    physical = oracle.physical_reference(orders, a, b, oracle.literal_rows(orders, a, b), max_candidates=1)
    wrong = deepcopy(base)
    assumed = prod(physical["coordinate_projection_sizes"])
    wrong["claim"].update(k=2*prod(orders)//assumed, rank_x=prod(orders)-1, rank_z=prod(orders)-1)
    cross = deepcopy(base)
    cross["schema"] = "qeclang.binomial_distance_certificate.v1"
    translated = construction(orders, *supports(orders, p, q, True))
    cases = (
        ("factor_limit", "budget_exhausted", certify_binomial_distance, (lift,), replace(LIMITS, max_factors=1)),
        ("reader_factor_limit", "budget_exhausted", check_binomial_distance, (lift, base), replace(LIMITS, max_factors=1)),
        ("volume_width", "budget_exhausted", certify_binomial_distance, (lift,), replace(LIMITS, max_integer_bits=4)),
        ("zero_steps", "budget_exhausted", certify_binomial_distance, (lift,), replace(LIMITS, max_steps=0)),
        ("reader_zero_steps", "budget_exhausted", check_binomial_distance, (lift, base), replace(LIMITS, max_steps=0)),
        ("wrong_projection_product", "invalid_record", check_binomial_distance, (lift, wrong), LIMITS),
        ("wrong_schema", "invalid_record", check_binomial_distance, (lift, cross), LIMITS),
        ("translated_source", "invalid_record", check_binomial_distance, (translated, base), LIMITS))
    for name, expected, func, args, policy in cases:
        result = func(*args, limits=policy)
        ok = result["status"] == expected and all(result[k] is None for k in CLAIMS)
        yield {"kind": "control", "case": name, "result": result, "expected": expected, "status": "checked" if ok else "error"}
    limited = (all(part["status"] == "candidate_limit" and part["lower"] <= base["claim"]["distance"] <= part["upper"]
                   for part in physical["sectors"].values()) and assumed == 16 and physical["subgroup_size"] == 8)
    yield {"kind": "control", "case": "physical_candidate_limit", "reference": physical,
           "status": "checked" if limited else "error"}
    sparse = certify_binomial_logical(lift, base, sector="x")
    yield {"kind": "control", "case": "cyclic_only_physical_support", "result": sparse,
           "status": "checked" if sparse["status"] == "unsupported" and sparse["certificate"] is None else "error"}


def main():
    runtime = runtime_provenance()
    paths = (Path(__file__), Path(oracle.__file__), Path(__file__).with_name("benchmark_binomial_distance.py"))

    def hashes():
        return {p.name: sha256(p.read_bytes()).hexdigest() for p in paths}
    scripts = hashes()

    def emit(row):
        print(json.dumps({"schema": SCHEMA, "runtime": runtime, "scripts": scripts, **row}, sort_keys=True,
                         allow_nan=False), flush=True)

    emit({"kind": "protocol", "groups": GROUPS, "additional_geometries": EXAMPLES, "limits": asdict(LIMITS),
          "physical_group_size_cap": 24, "physical_candidates_per_sector": 750_000})
    counts, failures = Counter(), []
    for args in specimens():
        row = observe(*args)
        counts[row["group"]] += 1
        emit(row)
        if row["status"] != "checked":
            failures.append({k: row[k] for k in ("group", "case", "orders", "p", "q")})
    for row in controls():
        counts["controls"] += 1
        emit(row)
        if row["status"] != "checked":
            failures.append({"control": row["case"]})
    stable = scripts == hashes() and runtime == runtime_provenance()
    valid = stable and not failures and counts == {
        "finite_grid": 392, "geometry": 9, "cyclic_embedding": 2, "large": 4, "controls": 10}
    emit({"kind": "summary", "counts": counts, "failed": failures, "source_stable": stable, "valid_campaign": valid})
    return 0 if valid else 2


if __name__ == "__main__":
    raise SystemExit(main())
