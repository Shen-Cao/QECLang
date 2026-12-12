"""Literal cyclic support populations and exact physical distances for small domains."""
from collections import Counter
from itertools import product

from benchmark_binomial_distance import require
from cyclic_domain.oracle import published_index, small_specs
from cyclic_quotient.publications import PRIMARY, PUBLISHED
from divisor_bound.physical import physical
from qeclang.constructions.cyclic_domain import CyclicDivisorSpec
from qeclang.constructions.records import fingerprint
from qeclang.experiments.study import _candidate


def _lift(order, s, t):
    return _candidate(tuple(sorted(-i % order for i in s)), t, order)


def census(inputs):
    args, left, right = inputs
    order, divisor, wa, wb, _ = args
    require(1 <= order <= 6, "literal optimum oracle is limited to twelve physical sites")
    members, counts = [], Counter()
    for index, (s, t) in enumerate(product(left, right)):
        lift = _lift(order, s, t)
        facts = physical(lift, s, t, None)
        distance = facts["distance"]
        counts[str(distance) if distance else "no_logicals"] += 1
        members.append({"index": index, "source": fingerprint(lift), "k": facts["k"], "distance": distance})
    maximum = max((m["distance"] for m in members if m["k"]), default=None)
    return {"size": len(members), "members": members, "maximum": maximum, "distances": counts,
            "population": "empty" if not members else "no_logicals" if maximum is None else "finite",
            "no_forced_factor": divisor == 1 and wa > 0 and wb > 0 and bool(wa % 2 or wb % 2)}


def contrasting_cases():
    for inputs in small_specs(6):
        if inputs[0][1:] in ((1, 3, 3, True), (3, 2, 4, True)):
            yield inputs


def published(name):
    _, order, k, s, t, d = next(p for p in PUBLISHED if p[0] == name)
    spec = CyclicDivisorSpec(order, {"A2": 0x7c39, "A3": 9}[name], len(s), len(t))
    oracle = published_index(order, spec.divisor, s, t)
    require(oracle["index"] == {"A2": 34, "A3": 29973}[name], "literal rank differs from the reference")
    return spec, {"id": name, "literature": PRIMARY, "reported_k": k, "reported_interval": d,
                  "source": fingerprint(_lift(order, s, t)), **oracle}
