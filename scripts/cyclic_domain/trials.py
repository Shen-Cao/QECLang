"""Physical comparisons for finite divisor domains and sampled large-domain choices."""
from collections import Counter
from dataclasses import asdict, replace
from itertools import product
import json
from math import comb

from benchmark_binomial_distance import forbid_physical_lowering, require
from cyclic_domain.oracle import physical, published_index
from cyclic_quotient.publications import PRIMARY
from cyclic_quotient.verification import timed
from qeclang.analysis.cyclic_quotient import certify_cyclic_quotient, check_cyclic_quotient
from qeclang.constructions.cyclic_domain import (
    CyclicDivisorSpec, DivisorLimits, build_cyclic_domain, certify_cyclic_choice, check_cyclic_choice,
    check_cyclic_count,
)
from qeclang.constructions.records import canonical_json, fingerprint, to_dict
from qeclang.experiments.study import _candidate


LIMITS = DivisorLimits()
READER = replace(LIMITS, max_order=512, max_terms=6)
FACTS = ("n", "k", "rank_x", "rank_z", "source", "index", "count_a", "count_b", "size", "dimension_floor")


def _literal(order, s, t):
    return _candidate(tuple(sorted(-j % order for j in s)), t, order)


def _prepare(row, spec, count_a, count_b):
    def total(weight):
        anchor = int(spec.anchored and weight > 0)
        return comb(spec.order-anchor, weight-anchor)

    row.update(spec=spec.to_dict(), unconstrained_pairs=total(spec.weight_a)*total(spec.weight_b))
    with forbid_physical_lowering():
        domain = timed(row, "build", build_cyclic_domain, spec, limits=LIMITS)
        checked = timed(row, "count_reader", check_cyclic_count, spec, domain.summary(), limits=READER)
    require(checked["status"] == "checked" and checked["size"] == domain.size,
            "independent population check failed")
    require((domain.count_a, domain.count_b, domain.size) == (count_a, count_b, count_a*count_b),
            "domain size disagrees with independent fixed-weight counts")
    row.update(count_a=count_a, count_b=count_b, size=domain.size, steps=domain.steps,
               reader_steps=checked["steps"],
               reduction_factor=row["unconstrained_pairs"]/domain.size if domain.size else None)
    return domain


def _choice(row, spec, domain, index, s, t, *, inspect):
    lift = _literal(spec.order, s, t)
    with forbid_physical_lowering():
        actual = timed(row, "rank", domain.rank, lift)
        selected = timed(row, "select", domain.select, index)
        require(actual == index and selected == lift, "lexicographic rank or selected ordered lift differs")
    native = timed(row, "physical", physical, lift, spec.order, s, t)
    floor = 2*(spec.divisor.bit_length()-1)
    require(native["k"] >= floor, "divisor overstates the native dimension")
    row["native_dimensions"][str(native["k"])] += 1
    if not inspect:
        return
    with forbid_physical_lowering():
        receipt = timed(row, "certify", certify_cyclic_choice, domain, index)
        require(receipt["status"] == "certified", "choice refused: " + str(receipt["reason"]))
        wire = canonical_json(receipt)
        check = timed(row, "inspect", check_cyclic_choice, spec, json.loads(wire), limits=READER)
    require(receipt["spec"] == spec.to_dict() and receipt["construction"] == to_dict(lift) and
            receipt["source"] == fingerprint(lift) and receipt["dimension_floor"] == floor and
            receipt["index"] == index and receipt["size"] == domain.size and
            (receipt["count_a"], receipt["count_b"]) == (domain.count_a, domain.count_b) and
            all(receipt[k] == v for k, v in native.items()), "choice differs from ordered input or native ranks")
    require(check["status"] == "checked" and all(check[k] == receipt[k] for k in FACTS),
            "independent choice reader failed")
    row["choices"].append({"receipt": receipt, "inspection": check, "receipt_bytes": len(wire.encode())})


def _small(row, args, left, right):
    spec = CyclicDivisorSpec(*args)
    domain = _prepare(row, spec, len(left), len(right))
    for i, (s, t) in enumerate(product(left, right)):
        _choice(row, spec, domain, i, s, t, inspect=i in (0, domain.size-1))


def _published(row, paper):
    name, order, k, s, t, _ = paper
    row["literature"] = {"id": name, "source": PRIMARY, "reported_k": k, "first_columns": [s, t]}
    lift = _literal(order, s, t)
    chart = timed(row, "source_chart", certify_cyclic_quotient, lift)
    cert = chart["certificate"]
    read = timed(row, "source_chart_reader", check_cyclic_quotient, lift, cert)
    require(read["status"] == "checked" and read["k"] == k, "source chart dimension differs")
    divisor = int(cert["sectors"]["z"]["g"], 16)
    spec = CyclicDivisorSpec(order, divisor, len(s), len(t))
    oracle = row["support_census"] = timed(row, "direct_single_supports", published_index, order, divisor, s, t)
    domain = _prepare(row, spec, oracle["count"], oracle["count"])
    _choice(row, spec, domain, oracle["index"], s, t, inspect=True)


def _repeated(row):
    # Modulo 1+x^m every residue must occur evenly. At order 2m an anchored
    # weight-four support consists of {0,m} and exactly one other opposite pair.
    m = 256
    spec = CyclicDivisorSpec(2*m, (1 << m) | 1, 4, 4)
    domain = _prepare(row, spec, m-1, m-1)
    for i in (0, domain.size//2, domain.size-1):
        a, b = divmod(i, m-1)
        s, t = ((0, j+1, m, m+j+1) for j in (a, b))
        _choice(row, spec, domain, i, s, t, inspect=True)


def observe(kind, *inputs):
    row = {"kind": kind, "status": "error", "choices": [], "native_dimensions": Counter(), "nanoseconds": Counter()}
    try:
        {"census": _small, "published": _published, "repeated_root": _repeated}[kind](row, *inputs)
        row["status"] = "checked"
    except Exception as exc:
        row["reason"] = f"{type(exc).__name__}: {exc}"[:4096]
    return row


def policies():
    return {"producer": asdict(LIMITS), "independent_reader": asdict(READER)}
