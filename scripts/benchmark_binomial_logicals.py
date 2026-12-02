"""Physical checks for shortest binomial logical operators and their minimum conjugates."""
from collections import Counter
from copy import deepcopy
from dataclasses import asdict, replace
from hashlib import sha256
from itertools import combinations, product
import json
from math import gcd
from pathlib import Path

import binomial_distance_oracle
import binomial_logical_oracle as oracle
from benchmark_binomial_distance import forbid_physical_lowering, require, timed
from qeclang.analysis.binomial_distance import certify_binomial_distance
from qeclang.analysis.binomial_logical_check import check_binomial_logical, to_native_binomial_witness
from qeclang.analysis.binomial_logicals import BinomialLogicalLimits, certify_binomial_logical
from qeclang.analysis.certificate_io import verify_certificate_record
from qeclang.analysis.certificates import certify_css_logical, verify_css_logical
from qeclang.constructions.records import fingerprint
from qeclang.experiments.study import _candidate
from qeclang.provenance import runtime_provenance

SCHEMA = "qeclang.binomial_logical_campaign.v1"
LIMITS = BinomialLogicalLimits(max_integer_bits=4096, max_steps=100_000, max_path_steps=128, max_support_indices=128)
NATIVE = dict(max_axis=204, max_matrix_bits=100_000, max_word_bits=512, max_lift_comparison_units=100_000)
BIG_ORDER = 2**2048 + 1
BIG_COMPONENTS = 2**511 + 1


def specimens():
    for order in range(2, 9):
        for a, b in product(combinations(range(order), 2), repeat=2):
            yield "physical_census", order, a, b, range(gcd(order, a[1]-a[0], b[1]-b[0]))
    yield "skew", 102, (0, 1), (0, 100), (0,)
    yield "skew", 102, (34, 35), (1, 101), (0,)
    yield "large_conjugate", BIG_ORDER, (0, 1), (0, 1), (0,)
    yield "large_component", 2*BIG_COMPONENTS, (5, 5 + BIG_COMPONENTS), (11, 11 + BIG_COMPONENTS), (BIG_COMPONENTS-1,)


def physical_check(row, lift, code, cert, expected_distance, a, b):
    sector = row["sector"]
    primary, dual = (oracle.pack(cert[k], code.n) for k in ("operator", "dual"))
    same, opposite = (code.hx, code.hz) if sector == "x" else (code.hz, code.hx)
    require(primary.bit_count() == expected_distance == cert["distance"]
            and dual.bit_count() == cert["conjugate_weight"] and opposite.matvec(primary) == same.matvec(dual) == 0
            and (primary & dual).bit_count() % 2 == 1, "physical syndrome, minimum distance, weight or odd pairing mismatch")
    if row["group"] == "physical_census":
        reference = timed(row, "physical_conjugate", oracle.minimum_conjugate, code.n//2, a, b, sector, cert["operator"])
        require(reference["weight"] == dual.bit_count(), "a lighter physical conjugate exists")
    else:
        reference = timed(row, "physical_conjugate", oracle.disjoint_lower_bound, code, sector, cert["operator"])
        require(reference["weight_lower_bound"] == dual.bit_count() == 51, "skew control failed its matching lower bound")
    row["physical_reference"] = reference
    arbitrary = timed(row, "arbitrary_native_dual", certify_css_logical, code, sector, primary)
    require(verify_css_logical(code, arbitrary) and arbitrary.dual.bit_count() >= dual.bit_count(),
            "general GF(2) witness solver returned an invalid or lighter conjugate")
    row["arbitrary_dual"] = {"weight": arbitrary.dual.bit_count(), "support_mask": hex(arbitrary.dual)}
    native = row["native_bridge"] = timed(row, "native_bridge", to_native_binomial_witness,
                                          lift, cert, code=code, limits=LIMITS, **NATIVE)
    require(native["status"] == "checked", "native bridge refused admitted sparse evidence")
    record = native["certificate"]
    require(verify_certificate_record(code, record, max_bits=NATIVE["max_word_bits"], max_axis=NATIVE["max_axis"])
            and int(record["certificate"]["operator"], 16) == primary and int(record["certificate"]["dual"], 16) == dual,
            "packed portable witness lost its actual support or odd logical pairing")


def observe(group, order, a, b, lift, distance_proof, expected_distance, code, sector, component):
    row = {"kind": "witness", "group": group, "order": order, "a": a, "b": b, "sector": sector,
           "component": component, "status": "error"}
    try:
        with forbid_physical_lowering():
            produced = row["producer"] = timed(row, "producer", certify_binomial_logical, lift, distance_proof,
                                                sector=sector, component=component, limits=LIMITS)
            expected = "operator_only" if group == "large_conjugate" else "paired"
            require(produced["status"] == expected, "sparse producer: " + str(produced["reason"]))
            cert = produced["certificate"]
            check = row["reader"] = timed(row, "reader", check_binomial_logical, lift, cert, limits=LIMITS)
            require(check["status"] == "checked" and check["evidence"] == expected
                    and cert["source"] == fingerprint(lift) and cert["sector"] == sector
                    and cert["component"] == component and cert["distance"] == expected_distance,
                    "sparse checker did not confirm this source, component or distance")
            if code is None:
                native = row["native_bridge"] = timed(row, "native_bridge", to_native_binomial_witness,
                                                      lift, cert, limits=LIMITS, **NATIVE)
                require(native["certificate"] is None and native["status"] == (
                    "operator_only" if expected == "operator_only" else "budget_exhausted"),
                    "large witness bypassed native axis or pairing admission")
                if group == "large_conjugate":
                    require(len(cert["operator"]) == 2 and cert["dual"] is None and cert["conjugate_weight"] == order,
                            "large partner limit lost its checked primary or minimum partner weight")
                else:
                    require(len(cert["operator"]) == len(cert["dual"]) == 2 and max(cert["operator"]) >= BIG_COMPONENTS,
                            "large-component paired path has wrong weight or site range")
        if code is not None:
            physical_check(row, lift, code, cert, expected_distance, a, b)
        row["status"] = "checked"
    except Exception as exc:
        row["error"] = {"type": type(exc).__name__, "reason": str(exc)[:4096]}
    return row


def controls():
    lift = _candidate((0, 1), (0, 1), BIG_ORDER)
    with forbid_physical_lowering():
        distance = certify_binomial_distance(lift)["certificate"]
        partial = certify_binomial_logical(lift, distance, sector="x", limits=LIMITS)["certificate"]
    wrong_site, wrong_weight = deepcopy(partial), deepcopy(partial)
    wrong_site["operator"][0] += 1
    wrong_weight["conjugate_weight"] -= 1
    cases = (("partial_wrong_site", "invalid_record", check_binomial_logical, (lift, wrong_site), {}),
             ("partial_wrong_companion", "invalid_record", check_binomial_logical, (lift, wrong_weight), {}),
             ("partial_native_tamper", "invalid_record", to_native_binomial_witness, (lift, wrong_weight), NATIVE),
             ("producer_zero_steps", "budget_exhausted", certify_binomial_logical, (lift, distance), {"sector": "x", "limits": replace(LIMITS, max_steps=0)}),
             ("primary_index_refusal", "budget_exhausted", certify_binomial_logical, (lift, distance), {"sector": "z", "limits": replace(LIMITS, max_support_indices=1)}),
             ("reader_zero_indices", "budget_exhausted", check_binomial_logical, (lift, partial), {"limits": replace(LIMITS, max_support_indices=0)}))
    for label, expected, call, args, options in cases:
        row = {"kind": "control", "case": label, "expected": expected, "status": "error"}
        try:
            with forbid_physical_lowering():
                result = row["result"] = timed(row, "control", call, *args, **{"limits": LIMITS, **options})
            require(result["status"] == expected and result.get("certificate") is None,
                    "corruption or quota control produced an unexpected result")
            row["status"] = "checked"
        except Exception as exc:
            row["error"] = {"type": type(exc).__name__, "reason": str(exc)[:4096]}
        yield row


def main():
    runtime = runtime_provenance()
    paths = (Path(__file__), Path(oracle.__file__), Path(binomial_distance_oracle.__file__),
             Path(__file__).with_name("benchmark_binomial_distance.py"))

    def hashes():
        return {p.name: sha256(p.read_bytes()).hexdigest() for p in paths}
    scripts = hashes()

    def emit(row):
        print(json.dumps({"schema": SCHEMA, "runtime": runtime, "scripts": scripts, **row}, sort_keys=True,
                         allow_nan=False), flush=True)

    emit({"kind": "protocol", "limits": asdict(LIMITS), "native_limits": NATIVE,
          "physical_orders": [2, 8], "skew_order": 102, "large_order": BIG_ORDER,
          "large_components": BIG_COMPONENTS, "physical_half_masks_per_sector_cap": 512})
    counts, failures = Counter(), []
    for group, order, a, b, components in specimens():
        lift = _candidate(a, b, order)
        with forbid_physical_lowering():
            proof = certify_binomial_distance(lift)["certificate"]
        code = None
        distances = {"x": 2, "z": 2}
        if group in ("physical_census", "skew"):
            code = lift.lower(max_bits=NATIVE["max_matrix_bits"], max_sites=NATIVE["max_axis"], max_blocks=4)
            if group == "physical_census":
                physical = binomial_distance_oracle.literal_binary_css(order, a, b)
                distances = {s: r["upper"] for s, r in physical["sectors"].items()}
            else:
                distances = {"x": 3, "z": 3}
        for sector in ("x", "z"):
            used = set()
            for component in components:
                row = observe(group, order, a, b, lift, proof, distances[sector], code, sector, component)
                if row["status"] == "checked" and group == "physical_census":
                    cert = row["producer"]["certificate"]
                    support = set(cert["operator"]) | set(cert["dual"])
                    if used.intersection(support):
                        row.update(status="error", error={"reason": "distinct components share physical sites"})
                    used.update(support)
                counts[group] += 1
                emit(row)
                if row["status"] != "checked":
                    failures.append({"group": group, "order": order, "a": a, "b": b, "sector": sector, "component": component})
    for row in controls():
        counts["controls"] += 1
        emit(row)
        if row["status"] != "checked":
            failures.append({"case": row["case"]})
    stable = hashes() == scripts and runtime_provenance() == runtime
    valid = stable and not failures and counts == {
        "physical_census": 3660, "skew": 4, "large_conjugate": 2, "large_component": 2, "controls": 6}
    emit({"kind": "summary", "valid_campaign": valid, "source_stable": stable, "counts": counts, "failed_cases": failures})
    return 0 if valid else 2


if __name__ == "__main__":
    raise SystemExit(main())
