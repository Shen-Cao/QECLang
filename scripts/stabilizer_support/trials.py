"""Small signed-group controls and a comparison of two order-24 cyclic members."""
from collections import Counter
from dataclasses import replace
import json

from benchmark_binomial_distance import require
from cyclic_quotient.physical_oracle import sites
from cyclic_quotient.publications import PUBLISHED
from cyclic_quotient.verification import timed
from qeclang.algebra import BinaryMatrix
from qeclang.analysis.stabilizer_support import (
    SupportLimits, certify_support_comparison, certify_support_profile, check_support_comparison, check_support_profile,
)
from qeclang.codes import CSSCode
from qeclang.constructions import five_qubit, shor, steane
from qeclang.constructions.cyclic_domain import CyclicDivisorSpec, build_cyclic_domain
from qeclang.constructions.records import canonical_json
from qeclang.experiments.study import _candidate
from qeclang.io import to_dict
from stabilizer_support.oracle import a3_profile, full_profile, local_transform, rotated_sectors


LIMITS = SupportLimits()
READER = replace(LIMITS, max_axis=48, max_words=8_388_604, max_table_entries=1024, max_pairs=2256)
SPEC = CyclicDivisorSpec(24, 9, 4, 4)
REFERENCE = {29973: PUBLISHED[2][3:5], 180505: ((0, 17, 21, 23), (0, 8, 17, 18))}


def _validate(profile, reference):
    require(all(profile[k] == v for k, v in reference.items()), "physical minimum profile differs")


def _profile(row, code):
    expected = row["reference"] = timed(row, "signed_closure", full_profile, code)
    result = row["result"] = timed(row, "producer", certify_support_profile, code, limits=LIMITS)
    require(result["status"] == "certified", "profile production refused")
    wire = canonical_json(result)
    row["receipt_bytes"] = len(wire.encode())
    check = row["inspection"] = timed(row, "reader", check_support_profile, code, json.loads(wire), limits=READER)
    require(check["status"] == "checked" and check["result_status"] == "certified", "profile inspection failed")
    _validate(result, expected)
    _validate(check, expected)


def _compare(row, left, right, references, criterion):
    row["left"], row["right"] = map(to_dict, (left, right))
    result = row["result"] = timed(row, "producer", certify_support_comparison, left, right, limits=LIMITS)
    status = "unresolved" if criterion == "matching_invariants" else "inequivalent"
    require(result["status"] == status and result["reason"] == criterion, "unexpected comparison verdict")
    wire = canonical_json(result)
    row["receipt_bytes"] = len(wire.encode())
    checked = row["inspection"] = timed(row, "reader", check_support_comparison, left, right, json.loads(wire),
                                       limits=READER)
    require(checked["status"] == "checked" and checked["result_status"] == status and
            checked["criterion"] == criterion, "independent reader disagrees with comparison")
    for side, ref in zip(("left", "right"), references, strict=True):
        _validate(result[side], ref)
        _validate(checked[side], ref)


def _comparison(row, left, right, criterion):
    references = [timed(row, "signed_closure", full_profile, code) for code in (left, right)]
    if row["case"] in ("bell", "five"):
        row["rotation"] = [timed(row, "rational_rotation", rotated_sectors, c) for c in (left, right)]
    _compare(row, left, right, references, criterion)


def _large(row):
    domain = build_cyclic_domain(SPEC)
    codes = [domain.select(i).lower(max_sites=48, max_bits=2880, max_blocks=4) for i in REFERENCE]
    row.update(domain=SPEC.to_dict(), indices=list(REFERENCE), first_columns=list(REFERENCE.values()))
    references = [timed(row, "raw_subsets", a3_profile, code, columns)
                  for code, columns in zip(codes, REFERENCE.values(), strict=True)]
    require(references[0]["intersections"] != references[1]["intersections"], "raw overlap histograms agree")
    _compare(row, *codes, references, "intersection_histogram")


def observe(case, *args):
    row = {"kind": "source", "case": case, "nanoseconds": Counter(), "status": "error"}
    try:
        if case == "census":
            order, a, b = args
            row.update(order=order, a=a, b=b)
            _profile(row, _candidate(a, b, order).lower())
        elif case == "a3":
            _large(row)
        else:
            _comparison(row, *args)
        row["status"] = "checked"
    except Exception as error:
        row["reason"] = f"{type(error).__name__}: {error}"[:4096]
    return row


def z_only(n, *rows):
    return CSSCode(BinaryMatrix((), n), BinaryMatrix(rows, n))


def cases(orders):
    for order in orders:
        masks = [tuple(sites(i)) for i in range(1 << order)]
        for a in masks:
            for b in masks:
                yield "census", order, a, b
    bell = CSSCode(BinaryMatrix((3, 3, 0), 2), BinaryMatrix((3,), 2))
    for name, code in (("free", z_only(3)), ("bell", bell), ("five", five_qubit()),
                       ("steane", steane()), ("shor", shor())):
        yield name, code, local_transform(code), "matching_invariants"
    # Equal minima and multiplicities. Two triples overlap on zero sites versus one.
    yield "triples", z_only(6, 7, 56), z_only(6, 7, 28), "intersection_histogram"
    # The higher-weight sectors differ even though the minimum profile agrees.
    yield "inconclusive", z_only(5, 1, 6), z_only(5, 1, 14), "matching_invariants"
