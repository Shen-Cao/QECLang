"""Bounded Table-3 bicycle audits and independent qldpc constructor/rank comparisons."""
import argparse
from dataclasses import asdict, replace
from hashlib import sha256
from importlib import metadata
import inspect
import json
from math import prod
from pathlib import Path
import subprocess
import sys
from time import perf_counter_ns

from qeclang.analysis.region import RegionSearchLimits
from qeclang.catalog.published_bb import bb_case, build_published_bb, published_bb_cases
from qeclang.codes import same_css_presentation
from qeclang.experiments.assessment import AssessmentLimits
from qeclang.experiments.published_bb import audit_published_bb
from qeclang.io import from_dict, to_dict
from qeclang.provenance import runtime_provenance
from qeclang.transforms import permute_qubits
from qeclang.workflow import ExecutionLimits, InspectionLimits
from qeclang.workflow.row_equivalence import verify_row_equivalence

SCHEMA = "qeclang.published_bb_campaign.v1"
PINNED_QLDPC = "0.4.1"
PRIMARY = ("bb_72", "bb_90", "bb_144")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def foreign_worker(request):
    """Receive only orders/exponents, never published distances or native matrices."""
    require(type(request) is dict and set(request) == {"orders", "a_terms", "b_terms"}, "invalid worker request")
    orders = request["orders"]
    require(type(orders) is list and len(orders) == 2 and
            all(type(v) is int and 1 <= v <= 30 for v in orders) and 2*prod(orders) <= 288,
            "foreign construction exceeds the fixed dimension cap")
    for key in ("a_terms", "b_terms"):
        require(type(request[key]) is list and len(request[key]) == 3, "expected three monomials")
        for term in request[key]:
            require(type(term) is list and len(term) == 2 and
                    all(type(v) is int and 0 <= v < order for v, order in zip(term, orders)),
                    "noncanonical monomial exponents")
    versions = {name: metadata.version(name) for name in ("qldpc", "numpy", "galois", "numba", "sympy")}
    require(versions["qldpc"] == PINNED_QLDPC, "foreign worker requires qldpc==0.4.1")
    from qldpc import codes
    from sympy.abc import x, y
    import galois
    from qeclang.interop.qldpc import from_qldpc
    def forbidden(*args, **kwargs):
        raise AssertionError("this campaign forbids foreign distance methods")
    for cls in (codes.CSSCode, codes.BBCode):
        for name in ("get_distance", "get_distance_exact", "get_distance_bound", "get_distance_if_known"):
            if callable(getattr(cls, name, None)):
                setattr(cls, name, forbidden)
    polynomials = [sum(x**a*y**b for a, b in request[key]) for key in ("a_terms", "b_terms")]
    external = codes.BBCode({x: orders[0], y: orders[1]}, *polynomials, field=2)
    require(list(map(str, external.symbols)) == ["x", "y"] and list(external.orders) == orders,
            "foreign variable/factor ordering changed")
    native = from_qldpc(external, max_axis=288, max_elements=2_000_000)
    ranks = [len(matrix.row_space()) for matrix in (external.matrix_x, external.matrix_z)]
    sources = {"qldpc_bb_constructor": inspect.getsourcefile(codes.BBCode),
               "galois_field_array": inspect.getsourcefile(galois.FieldArray.row_space)}
    return {"status": "observed", "n": native.n, "k": native.n-sum(ranks),
            "rank_x": ranks[0], "rank_z": ranks[1], "code": to_dict(native),
            "symbol_order": ["x", "y"], "constructor_input": request, "versions": versions,
            "source_hashes": {key: sha256(Path(path).read_bytes()).hexdigest() for key, path in sources.items()},
            "foreign_distance_methods_blocked": True, "foreign_distance_metadata_read": False,
            "rank_method": "GF2 FieldArray.row_space on raw check arrays"}


def foreign_call(identifier, interpreter, timeout):
    case = bb_case(identifier)
    request = {"orders": list(case.orders), "a_terms": [list(t) for t in case.a_terms],
               "b_terms": [list(t) for t in case.b_terms]}
    start = perf_counter_ns()
    try:
        process = subprocess.run([str(interpreter), str(Path(__file__).resolve()), "--worker"],
            input=json.dumps(request), text=True, capture_output=True, timeout=timeout, check=False)
        require(process.returncode == 0, process.stderr[:4096] or "foreign worker exited unsuccessfully")
        require(len(process.stdout) <= 1_000_000, "foreign response exceeds its output cap")
        result = json.loads(process.stdout)
        require(type(result) is dict, "foreign response must be an object")
    except subprocess.TimeoutExpired:
        result = {"status": "timeout", "reason": "foreign constructor/rank worker exceeded timeout"}
    except Exception as exception:
        result = {"status": "error", "error_type": type(exception).__name__, "reason": str(exception)[:4096]}
    result["elapsed_nanoseconds"] = perf_counter_ns()-start
    return result


def compare_foreign(identifier, audit, foreign):
    require(foreign["status"] == "observed", "no completed foreign constructor/rank observation")
    assessment = audit["assessment"]
    require(assessment is not None and assessment["k"] is not None, "native certified ranks unavailable")
    require(all(foreign[key] == assessment[key] for key in ("n", "k", "rank_x", "rank_z")),
            "foreign ranks differ from native checked ranks")
    native = build_published_bb(identifier).lower(max_bits=2_000_000, max_blocks=4, max_sites=288)
    other = from_dict(foreign["code"], max_qubits=288, max_checks=288, max_bits=2_000_000)
    order, width = bb_case(identifier).orders
    size = order*width
    inverted = [((-i) % order)*width + (-j) % width for i in range(order) for j in range(width)]
    candidates = (("identity", list(range(native.n)), list(range(size))),
                  ("both_cyclic_coordinates_inverted", inverted + [size+i for i in inverted], inverted))
    for name, permutation, check_rows in candidates:
        moved = permute_qubits(native, permutation)
        maps = {f"{sector}_{direction}": [[index] for index in check_rows]
                for sector in ("x", "z") for direction in ("forward", "reverse")}
        try:
            guarantees = verify_row_equivalence(moved, other, maps)
        except ValueError:
            continue
        return {"status": "verified_relation", "convention": name, "permutation": permutation,
                "maps": maps, "guarantees": list(guarantees),
                "identical_ordered_checks": same_css_presentation(native, other),
                "rank_comparison": "all_four_parameters_match", "distance_comparison": "not_attempted"}
    return {"status": "unresolved_relation", "reason": "neither predeclared coordinate/row relation verified",
            "rank_comparison": "all_four_parameters_match", "distance_comparison": "not_attempted"}


def policies():
    assessment = AssessmentLimits(max_axis=288, max_matrix_bits=2_000_000, max_rank_bits=8_000_000,
        max_rank_rows=100_000, max_basis_bits=0, exclusion_through=5, max_exclusion_steps=20_000_000,
        max_exclusion_bits=8_000_000, max_exclusion_indices=100_000,
        execution=ExecutionLimits(max_basis_bits=0, max_candidates=0, max_exclusion_steps=0,
                                  max_exclusion_verify_steps=50_000_000),
        inspection=InspectionLimits(max_exclusion_verify_steps=25_000_000))
    region = RegionSearchLimits(max_axis=288, max_region=144, max_matrix_bits=8_000_000,
                                max_candidates=4095, max_steps=5_000_000)
    return assessment, region


def specimen(identifier, assessment, region, interpreter, timeout, *, control=None):
    row = {"kind": "specimen", "id": identifier, "control": control,
           "assessment_limits": asdict(assessment), "region_limits_per_sector": asdict(region)}
    start = perf_counter_ns()
    try:
        audit = audit_published_bb(identifier, limits=assessment, region_limits=region, max_convention_steps=100_000)
        row["audit"] = audit
        row["native_elapsed_nanoseconds"] = perf_counter_ns()-start
        if identifier == "bb_360":
            row["status"] = "expected_admission_refusal" if audit["status"] == "partial" and audit["assessment"] is None else "unexpected_control"
            return row
        foreign = foreign_call(identifier, interpreter, timeout)
        row["foreign"] = foreign
        row["foreign_comparison"] = compare_foreign(identifier, audit, foreign)
        row["status"] = ("checked_campaign_row" if audit["status"] in ("checked", "bounded", "partial")
                          and row["foreign_comparison"]["status"] == "verified_relation" else "unexpected_outcome")
    except Exception as exception:
        row.update(status="failed", error={"type": type(exception).__name__, "reason": str(exception)[:4096]})
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--foreign-python", type=Path, default=Path(sys.executable))
    parser.add_argument("--timeout", type=float, default=60)
    args = parser.parse_args()
    if args.worker:
        try:
            raw = sys.stdin.read(65_537)
            require(len(raw) <= 65_536, "worker request exceeds byte cap")
            result = foreign_worker(json.loads(raw))
        except Exception as exception:
            result = {"status": "error", "error_type": type(exception).__name__, "reason": str(exception)[:4096]}
        print(json.dumps(result, sort_keys=True, allow_nan=False))
        return 0
    if not 0 < args.timeout <= 300:
        parser.error("foreign timeout must be finite and in (0,300]")
    runtime = runtime_provenance()
    script_hash = sha256(Path(__file__).read_bytes()).hexdigest()
    assessment, region = policies()
    rows = [{"kind": "literature_table", "cases": [case.to_dict() for case in published_bb_cases()]}]
    rows += [specimen(case, assessment, region, args.foreign_python, args.timeout) for case in PRIMARY]
    rows.append(specimen("bb_288", replace(assessment, max_exclusion_steps=0), region,
                         args.foreign_python, args.timeout, control="zero_global_exclusion"))
    rows.append(specimen("bb_360", assessment, region, args.foreign_python, args.timeout,
                         control="physical_axis_refusal"))
    valid = all(row.get("status") in ("checked_campaign_row", "expected_admission_refusal") for row in rows[1:])
    stable = runtime_provenance() == runtime and sha256(Path(__file__).read_bytes()).hexdigest() == script_hash
    summary = {"kind": "summary", "valid_campaign": valid and stable, "source_stable": stable,
               "foreign_distance_searches": 0,
               "outcomes": {row["id"]: row["status"] for row in rows[1:]}}
    for row in rows + [summary]:
        print(json.dumps({"schema": SCHEMA, "runtime": runtime, "script_sha256": script_hash,
                          "foreign_timeout_seconds": args.timeout, **row}, sort_keys=True, allow_nan=False))
    return 0 if summary["valid_campaign"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
