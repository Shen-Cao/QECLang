"""Independently audit component labels, physical paths and conjugates of product binomial codes."""
from collections import Counter
from copy import deepcopy
from dataclasses import asdict, replace
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path

import abelian_binomial_oracle
import benchmark_abelian_binomials as previous
from benchmark_binomial_distance import forbid_physical_lowering, require, timed
from binomial_logical_oracle import pack
import product_logical_oracle as oracle
from qeclang.analysis.binomial_distance import certify_binomial_distance
from qeclang.analysis.binomial_logical_check import check_binomial_logical, to_native_binomial_witness
from qeclang.analysis.binomial_logicals import BinomialLogicalLimits, PRODUCT_SCHEMA, certify_binomial_logical
from qeclang.analysis.certificate_io import verify_certificate_record
from qeclang.analysis.certificates import certify_css_logical, verify_css_logical
from qeclang.constructions.records import fingerprint
from qeclang.provenance import runtime_provenance

SCHEMA = "qeclang.product_logical_campaign.v1"
LIMITS = BinomialLogicalLimits(max_integer_bits=4096, max_steps=100_000, max_factors=16, max_path_steps=128,
                              max_support_indices=128, max_coordinate_steps=512)
NATIVE = dict(max_axis=204, max_matrix_bits=100_000, max_word_bits=512, max_lift_comparison_units=200_000)
T = 2**1023 + 1


def specimens():
    for group, name, orders, p, q, shifted, _ in previous.specimens():
        if group != "large":
            yield group, name, orders, p, q, shifted, None
    for shifted in (False, True):
        yield "skew", "shifted" if shifted else "zero", (2, 51), (1, 1), (0, 49), shifted, None
    for name, orders, p, q, components, anchor, d, partner in (
        ("long_partner", (2, T), (1, 0), (0, 1), 1, (0, 0), 2, T),
        ("hidden", (3, 5, T), (1, 0, 0), (0, 1, 0), T, (0, 0, T-1), 3, 5),
        ("many_factors", (2,)*15 + (2*T,), (1,)*15+(T,), (1,)*15+(T,), 2**15*T,
         (0,) + (1,)*14 + (2*T-1,), 2, 2)):
        yield "large", name, orders, p, q, True, {"components": components, "anchor": anchor, "d": d, "partner": partner}


def physical(row, cert, data, code, lift):
    s, c = row["sector"], row["component"]
    opposite = "z" if s == "x" else "x"
    xz = (data["hx"], data["hz"]) if s == "x" else (data["hz"], data["hx"])
    op, dual = (pack(cert[k], code.n) for k in ("operator", "dual"))
    require(op.bit_count() == cert["distance"] and dual.bit_count() == cert["conjugate_weight"]
            and not any((op & h).bit_count() % 2 for h in xz[1]) and not any((dual & h).bit_count() % 2 for h in xz[0])
            and (op & dual).bit_count() % 2 == 1, "physical syndrome, support weight or odd pairing differs")
    anchor = data["anchors"][c]
    vertices = oracle.membership(data, cert["operator"], s, c)
    oracle.membership(data, cert["dual"], opposite, c)
    require(cert["operator_offset"] == [0, 0] and anchor in vertices, "primary misses the canonical coset anchor")
    row.update(anchor=anchor, radix=data["radix"], naive_vertex_errors=data["naive_vertex_errors"])
    exact = row["graph_oracle"] = timed(row, "graph_oracle", oracle.min_odd_cycle, xz[0], op)
    require(dual.bit_count() == exact["weight"], "two-sheet shortest odd cycle contradicts claimed minimum conjugate")
    if row["group"] == "finite_grid":
        half = row["half_join"] = timed(row, "half_join", oracle.half_join, xz[0], op)
        require(half["weight"] == exact["weight"], "full physical half-block search disagrees with graph minimum")
    arbitrary = timed(row, "native_dual", certify_css_logical, code, s, op)
    require(verify_css_logical(code, arbitrary) and arbitrary.dual.bit_count() >= exact["weight"],
            "general GF(2) witness solver disagrees with the physical minimum")
    row["arbitrary_dual_weight"] = arbitrary.dual.bit_count()
    bridge = row["native_bridge"] = timed(row, "native_bridge", to_native_binomial_witness, lift, cert,
                                          code=code, limits=LIMITS, **NATIVE)
    require(bridge["status"] == "checked" and verify_certificate_record(code, bridge["certificate"],
            max_bits=NATIVE["max_word_bits"], max_axis=NATIVE["max_axis"]), "native certificate failed")
    exported = bridge["certificate"]["certificate"]
    require(int(exported["operator"], 16) == op and int(exported["dual"], 16) == dual,
            "native witness lost the physical support labels")


def observe(spec, sector, component, lift, proof, data, code, d):
    group, name, orders, p, q, shifted, analytic = spec
    row = {"kind": "witness", "group": group, "case": name, "orders": orders, "p": p, "q": q, "shifted": shifted,
           "component": component, "sector": sector, "status": "error"}
    try:
        with forbid_physical_lowering():
            out = row["producer"] = timed(row, "producer", certify_binomial_logical, lift, proof, sector=sector,
                                           component=component, limits=LIMITS)
            expected = "operator_only" if name == "long_partner" else "paired"
            require(out["status"] == expected, "sparse producer: " + str(out["reason"]))
            cert = out["certificate"]
            check = row["reader"] = timed(row, "reader", check_binomial_logical, lift, cert, limits=LIMITS)
            require(check["status"] == "checked" and check["evidence"] == expected and cert["schema"] == PRODUCT_SCHEMA
                    and cert["distance"] == d and cert["source"] == fingerprint(lift) and cert["component"] == component
                    and cert["sector"] == sector, "sparse evidence does not confirm the selected physical logical")
            size = len(cert["operator"]) + len(cert["dual"] or [])
            require(out["coordinate_steps"] == check["coordinate_steps"] == len(orders)*size,
                    "per-factor physical-coordinate ledger differs from the admitted support size")
            if analytic:
                require(tuple(check["component_anchor"]) == tuple(check["operator_anchor"]) == analytic["anchor"]
                        and cert["conjugate_weight"] == analytic["partner"], "large-case anchor or partner differs")
                native = row["native_bridge"] = timed(row, "native_bridge", to_native_binomial_witness, lift, cert,
                                                      limits=LIMITS, **NATIVE)
                require(native["certificate"] is None and native["status"] == (
                    "operator_only" if expected == "operator_only" else "budget_exhausted"), "large bridge bypassed admission")
        if data is not None:
            physical(row, cert, data, code, lift)
            require(tuple(check["operator_anchor"]) == tuple(check["component_anchor"]) == data["anchors"][component],
                    "reader's anchor differs from the independent graph traversal")
            if group == "skew":
                require(cert["conjugate_weight"] == 51, "skew input failed the expected physical minimum")
        row["status"] = "checked"
    except Exception as exc:
        row["error"] = {"type": type(exc).__name__, "reason": str(exc)[:4096]}
    return row


def skew_check(data, code):
    for same, opposite in ((code.hx, data["hz"]), (code.hz, data["hx"])):
        columns = [sum(((r >> i) & 1) << j for j, r in enumerate(opposite)) for i in range(code.n)]
        require(all(columns) and all(same.contains((1 << i) | (1 << j)) for i, j in combinations(range(code.n), 2)
                                    if columns[i] == columns[j]), "skew primal has a weight-one/two logical")


def setup(spec):
    group, _, orders, p, q, shifted, analytic = spec
    a, b = previous.supports(orders, p, q, shifted)
    lift = previous.construction(orders, a, b)
    with forbid_physical_lowering():
        previous_distance = certify_binomial_distance(lift)
        require(previous_distance["status"] == "exact", "input distance certificate unavailable")
    proof = previous_distance["certificate"]
    if analytic is not None:
        require(proof["claim"]["k"] == 2*analytic["components"], "analytic component count differs")
        return lift, proof, None, None, (analytic["components"]-1,), dict.fromkeys(("x", "z"), analytic["d"])
    data = oracle.physical_group(orders, a, b)
    code = lift.lower(max_sites=NATIVE["max_axis"], max_bits=NATIVE["max_matrix_bits"], max_blocks=4)
    require((code.hx.rows, code.hz.rows) == (data["hx"], data["hz"]) and code.k == 2*len(data["anchors"]),
            "literal checks, subgroup traversal or independent physical dimension differs")
    if group == "skew":
        skew_check(data, code)
        distances = dict.fromkeys(("x", "z"), 3)
    else:
        exact = abelian_binomial_oracle.physical_reference(orders, a, b, (data["hx"], data["hz"]))
        require(all(s["status"] == "exact" for s in exact["sectors"].values()), "primary distance oracle incomplete")
        distances = {s: v["lower"] for s, v in exact["sectors"].items()}
    return lift, proof, data, code, range(len(data["anchors"])), distances


def translate(sites, data, step, *, flat):
    volume = len(data["group"])
    def site(i):
        block, j = divmod(i, volume)
        shifted = (j-1) % volume if flat else data["labels"][oracle.add(data["group"][j], step, data["orders"])]
        return block*volume + shifted
    return sorted(site(i) for i in sites)


def controls():
    rect = ("control", "rectangle", (3, 4), (1, 0), (0, 1), False, None)
    lift, proof, data, _, _, _ = setup(rect)
    original = certify_binomial_logical(lift, proof, sector="z", limits=LIMITS)["certificate"]
    correct, flat, wrong_offset = deepcopy(original), deepcopy(original), deepcopy(original)
    for ref in (correct, flat, wrong_offset):
        ref["operator_offset"] = [0, -1]
    for key in ("operator", "dual"):
        correct[key] = translate(original[key], data, (0, -1), flat=False)
        flat[key] = translate(original[key], data, (0, -1), flat=True)
    require(flat != correct, "wrap control must distinguish flat and coordinate translations")
    diag = ("control", "naive", (4, 4), (1, 1), (1, 1), False, None)
    diag_lift, diag_proof, geom, _, _, _ = setup(diag)
    wrong_component = certify_binomial_logical(diag_lift, diag_proof, sector="z", limits=LIMITS)["certificate"]
    touched = oracle.membership(geom, wrong_component["operator"], "z", 0)
    bad = [tuple(c % s for c, s in zip(point, geom["radix"])) for point in touched]
    wrong_component["component"] = next(geom["anchors"].index(pt) for pt in sorted(bad) if geom["anchors"].index(pt) != 0)
    huge = next(s for s in specimens() if s[1] == "many_factors")
    big_lift, big_proof, _, _, comps, _ = setup(huge)
    row = certify_binomial_logical(big_lift, big_proof, sector="x", component=comps[0], limits=LIMITS)
    require(row["status"] == "paired", "large component control requires a complete starting pair")
    big = row["certificate"]
    width = len(huge[2])
    primary, pair = width*len(big["operator"]), width*(len(big["operator"])+len(big["dual"]))
    cases = (
        ("coordinate_wrap", "checked", check_binomial_logical, (lift, correct), {}),
        ("flat_wrap", "invalid_record", check_binomial_logical, (lift, flat), {}),
        ("offset_without_translation", "invalid_record", check_binomial_logical, (lift, wrong_offset), {}),
        ("naive_component", "invalid_record", check_binomial_logical, (diag_lift, wrong_component), {}),
        ("factor_limit", "budget_exhausted", check_binomial_logical, (big_lift, big), {"limits": replace(LIMITS, max_factors=15)}),
        ("primary_coordinates", "budget_exhausted", certify_binomial_logical, (big_lift, big_proof),
         {"sector": "x", "component": comps[0], "limits": replace(LIMITS, max_coordinate_steps=primary-1)}),
        ("partner_coordinates", "operator_only", certify_binomial_logical, (big_lift, big_proof),
         {"sector": "x", "component": comps[0], "limits": replace(LIMITS, max_coordinate_steps=pair-1)}),
        ("reader_coordinates", "budget_exhausted", check_binomial_logical, (big_lift, big),
         {"limits": replace(LIMITS, max_coordinate_steps=pair-1)}),
    )
    for label, expected, function, args, options in cases:
        row = {"kind": "control", "case": label, "expected": expected, "status": "error"}
        try:
            with forbid_physical_lowering():
                result = row["result"] = timed(row, "control", function, *args, **{"limits": LIMITS, **options})
            require(result["status"] == expected, "control returned an incorrect evidence status")
            if expected == "operator_only":
                require(result["certificate"]["dual"] is None and result["coordinate_steps"] == primary,
                        "partial result exceeded its coordinate allowance")
            row["status"] = "checked"
        except Exception as exc:
            row["error"] = {"type": type(exc).__name__, "reason": str(exc)[:4096]}
        yield row


def main():
    runtime = runtime_provenance()
    paths = [Path(__file__)] + [Path(__file__).with_name(s + ".py") for s in (
        "product_logical_oracle", "abelian_binomial_oracle", "benchmark_abelian_binomials",
        "benchmark_binomial_distance", "binomial_logical_oracle")]

    def hashes():
        return {p.name: sha256(p.read_bytes()).hexdigest() for p in paths}
    scripts = hashes()

    def emit(row):
        print(json.dumps({"schema": SCHEMA, "runtime": runtime, "scripts": scripts, **row},
                         allow_nan=False, sort_keys=True), flush=True)

    emit({"kind": "protocol", "groups": previous.GROUPS, "geometry": previous.EXAMPLES, "limits": asdict(LIMITS),
          "native": NATIVE, "large_parameter": T, "max_volume_graph_oracle": 102, "max_volume_half_join": 9})
    counts, failures = Counter(), []
    for spec in specimens():
        try:
            lift, proof, data, code, comps, distances = setup(spec)
        except Exception as exc:
            failure = {"group": spec[0], "case": spec[1], "orders": spec[2], "p": spec[3], "q": spec[4],
                       "error": {"type": type(exc).__name__, "reason": str(exc)[:4096]}}
            failures.append(failure)
            emit({"kind": "setup", "status": "error", **failure})
            continue
        for sector in ("x", "z"):
            for component in comps:
                row = observe(spec, sector, component, lift, proof, data, code, distances[sector])
                counts[spec[0]] += 1
                emit(row)
                if row["status"] != "checked":
                    failures.append({k: row[k] for k in ("group", "case", "sector", "component", "orders", "p", "q")})
    for row in controls():
        counts["controls"] += 1
        emit(row)
        if row["status"] != "checked":
            failures.append({"case": row["case"]})
    stable = scripts == hashes() and runtime == runtime_provenance()
    valid = stable and not failures and counts == {
        "finite_grid": 1324, "geometry": 44, "cyclic_embedding": 6, "skew": 4, "large": 6, "controls": 8}
    emit({"kind": "summary", "counts": counts, "failed": failures, "source_stable": stable, "valid_campaign": valid})
    return 0 if valid else 2


if __name__ == "__main__":
    raise SystemExit(main())
