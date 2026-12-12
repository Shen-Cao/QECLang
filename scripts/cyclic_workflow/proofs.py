"""Generate one child evidence set for a direct program and a shifted four-copy program."""
from collections import Counter
from hashlib import sha256

from benchmark_binomial_distance import require
from cyclic_components.cases import scaled
from cyclic_quotient.distance_trial import LIMITS as ORBIT
from cyclic_quotient.publications import PUBLISHED
from cyclic_quotient.verification import timed
from qeclang.analysis.cyclic_quotient import certify_cyclic_quotient, synthesize_cyclic_logical
from qeclang.analysis.cyclic_quotient.distance import certify_cyclic_distance
from qeclang.analysis.cyclic_quotient.low_weight import CyclicLowWeightLimits, certify_cyclic_low_weight
from qeclang.constructions.cyclic_components import factor_cyclic_components
from qeclang.constructions.records import canonical_json, fingerprint
from qeclang.experiments.study import _candidate


LOW = CyclicLowWeightLimits()


def bases():
    for name, order, k, first, second, _ in PUBLISHED:
        yield name, (order, tuple(sorted(-i % order for i in first)), second), k
    yield "orbit15", (15, (0, 13, 14), (0, 1, 3, 4)), 4
    yield "no_logicals", (5, (0,), (0, 2)), 0


def _probes(row, lift, cert, k):
    """Reproduce the four coordinate requests per sector of the published quotient campaign."""
    d = k//2
    labels = (1, 1 << d, (1 << (d-1)) | (1 << d), (1 << k)-1)
    probes = []
    for sector in ("x", "z"):
        for label in labels:
            coords = [hex(label % (1 << d)), hex(label >> d)]
            record = timed(row, "synthesis", synthesize_cyclic_logical, lift, cert, sector=sector,
                           coordinates=coords, limits=LOW.quotient)
            require(record["status"] == "logical", "synthesis did not yield a logical")
            probes.append(record)
    row["probes"] = [{k: r[k] for k in ("sector", "coordinates", "weight", "dual_weight", "steps")} for r in probes]
    return min(probes, key=lambda r: r["weight"])


def prepare(name, spec, k):
    order, a, b = spec
    lift = _candidate(a, b, order)
    row = {"kind": "preparation", "case": name, "source": fingerprint(lift), "nanoseconds": Counter()}
    chart = timed(row, "chart", certify_cyclic_quotient, lift, limits=LOW.quotient)
    require(chart["status"] == "certified" and chart["k"] == k, "unexpected chart dimension")
    row["chart_steps"] = chart["steps"]
    cert = chart["certificate"]
    records = []
    if name == "orbit15":
        orbit = timed(row, "orbit", certify_cyclic_distance, lift, cert, limits=ORBIT)
        require(orbit["status"] == "exact" and orbit["lower_bound"] == orbit["upper_bound"] == 3,
                "orbit proof did not close")
        row["orbit_usage"] = orbit["usage"]
        records.append(orbit)
        lo = hi = 3
    elif k:
        low = timed(row, "low_weight", certify_cyclic_low_weight, lift, cert, limits=LOW)
        require(low["status"] == "bounded" and low["lower_bound"] == 4, "low-weight proof did not reach four")
        row["low_weight"] = {k: low[k] for k in ("chart_steps", "steps", "lower_bound", "upper_bound")}
        witness = _probes(row, lift, cert, k)
        records.extend((low, witness))
        lo, hi = low["lower_bound"], min(low["upper_bound"], witness["weight"], witness["dual_weight"])
        require(name != "A3" or (low["upper_bound"], hi) == (16, 8), "A3 must require a strictly better upper")
    else:
        lo = hi = None
    row["expected"] = {"lower_bound": lo, "upper_bound": hi, "distance": lo if lo == hi else None,
                       "status": "no_logicals" if not k else "exact" if lo == hi else "bounded"}
    row["evidence_sha256"] = sha256(canonical_json([cert, records]).encode()).hexdigest()
    length, left, right = scaled(order, a, b, 4, 1, 2)
    parent = _candidate(left, right, length)
    factor = timed(row, "factor", factor_cyclic_components, parent)
    relation = factor["certificate"]
    require(relation["copies"] == 4 and relation["child"] == row["source"], "unexpected normalized child")
    row["factor_steps"] = factor["steps"]
    return row, cert, records, ((lift, None), (parent, relation))
