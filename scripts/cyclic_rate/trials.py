"""Compare a rate receipt to physical ranks or independently counted divisor populations."""
from collections import Counter
from dataclasses import replace
import json
from math import comb

from benchmark_binomial_distance import forbid_physical_lowering, require
from cyclic_quotient.verification import timed
from cyclic_rate.oracle import cover, focal, literal
from qeclang.constructions.cyclic_domain import (
    CyclicDivisorSpec, DivisorLimits, build_cyclic_domain, check_cyclic_count,
)
from qeclang.constructions.cyclic_rate import RateLimits, certify_cyclic_rate, check_cyclic_rate
from qeclang.constructions.records import canonical_json


LIMITS = RateLimits()
READER = replace(LIMITS, max_order=63, max_terms=6, max_supports=600_000)
DIVISOR = DivisorLimits(max_order=63, max_terms=5, max_half_tuples=50_000, max_steps=1_000_000)
FIELDS = ("supports_examined", "products", "total_pairs", "anchored_pairs", "eligible_pairs",
          "eligible_anchored_pairs", "seed_a", "seed_b", "classes", "histogram", "domains")


def _check(row, spec):
    result = row["result"] = timed(row, "producer", certify_cyclic_rate, spec, limits=LIMITS)
    require(result["status"] == "certified", "production refused: " + str(result["reason"]))
    wire = canonical_json(result)
    row["receipt_bytes"] = len(wire.encode())
    check = row["inspection"] = timed(row, "reader", check_cyclic_rate, spec, json.loads(wire), limits=READER)
    require(check["status"] == "checked" and all(check[k] == result[k] for k in FIELDS),
            "rate receipt differs from independent inspection")
    return result


def _histogram(classes):
    counts = Counter()
    for g, amount in classes.items():
        counts[2*(g.bit_length()-1)] += amount
    return counts


def _compare(row, spec, result, populations):
    a, b, pair = populations
    require(result["total_pairs"] == comb(spec.order, spec.weight_a) * comb(spec.order, spec.weight_b)
            and result["anchored_pairs"] == sum(pair[1].values()), "unconstrained pair totals differ")
    examined = sum(a[1].values()) + (0 if spec.weight_a == spec.weight_b else sum(b[1].values()))
    require(result["supports_examined"] == examined and result["products"] == len(a[0])*len(b[0]),
            "single support or group-pair counts differ")
    for slot, key in enumerate(("total", "anchored")):
        for field, expected in (("seed_a", a[slot]), ("seed_b", b[slot]), ("classes", pair[slot])):
            require(len(result[field]) == len(expected) and
                    {int(entry["gcd"], 16): entry[key] for entry in result[field]} == expected,
                    f"{field} counts differ under the {key} convention")
        require(all(entry["k"] == 2*(int(entry["gcd"], 16).bit_length()-1) for entry in result["classes"]),
                "logical dimension differs from the exact gcd degree")
        require({entry["k"]: entry[key] for entry in result["histogram"]} == _histogram(pair[slot]),
                "logical dimension histogram differs")
        domain_sizes, counts = cover(pair[slot], spec.min_k)
        require({int(d["divisor"], 16): d[key] for d in result["domains"]} == domain_sizes and
                len(domain_sizes) == len(result["domains"]), "minimal divisor populations differ")
        eligible = "eligible_pairs" if slot == 0 else "eligible_anchored_pairs"
        require(result[eligible] == counts["union"], "eligible count differs from the union")
        row[key+"_coverage"] = counts


def _domains(row, spec, result):
    """Check each overlapping domain by counting compatible halves in each convention."""
    checks = []
    for d in result["domains"]:
        for key in ("anchored", "total"):
            member = CyclicDivisorSpec(spec.order, int(d["divisor"], 16), spec.weight_a,
                                       spec.weight_b, key == "anchored")
            domain = timed(row, "domain_build", build_cyclic_domain, member, limits=DIVISOR)
            review = timed(row, "domain_reader", check_cyclic_count, member, domain.summary(), limits=DIVISOR)
            require(review["status"] == "checked" and review["size"] == d[key],
                    "indexed divisor population differs from weighted census")
            checks.append({"divisor": d["divisor"], "anchored": member.anchored, "size": domain.size,
                           "build_steps": domain.steps, "reader_steps": review["steps"]})
    row["domain_checks"] = checks


def observe(spec, *, large=False):
    row = {"kind": "focal" if large else "census", "spec": spec.to_dict(),
           "status": "error", "nanoseconds": Counter()}
    try:
        with forbid_physical_lowering():
            result = _check(row, spec)
        populations = timed(row, "cyclic_rows" if large else "native_pairs", focal if large else literal, spec)
        _compare(row, spec, result, populations)
        if large:
            with forbid_physical_lowering():
                _domains(row, spec, result)
            if spec.order == 63:
                a2, = (d for d in result["domains"] if d["divisor"] == "0x7c39")
                exact, = (c for c in result["classes"] if c["gcd"] == a2["divisor"])
                require(exact["k"] == 28 and exact["anchored"] == a2["anchored"] == 900,
                        "A2 divisor does not reproduce the previously indexed population")
        row["status"] = "checked"
    except Exception as error:
        row["reason"] = f"{type(error).__name__}: {error}"[:4096]
    return row
