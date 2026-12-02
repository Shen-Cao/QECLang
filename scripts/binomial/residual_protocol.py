"""Shared subjects and physical checks for binomial residual experiments."""
from collections import Counter
from hashlib import sha256
from time import perf_counter_ns

from binomial import residual_oracle as oracle
from benchmark_abelian_binomials import construction, supports
from benchmark_binomial_distance import require
from qeclang.analysis.binomial_distance import certify_binomial_distance
from qeclang.analysis.binomial_residual import BinomialResidualLimits, classify_binomial_residual
from qeclang.analysis.binomial_residual.check import check_binomial_residual
from qeclang.constructions.records import canonical_json, fingerprint


LIMITS = BinomialResidualLimits(max_integer_bits=4096, max_factors=16, max_steps=100_000,
                              max_input_sites=128, max_coordinate_steps=2048)
FACTS = ("basis", "weight", "syndrome", "classification", "logical_components")


def subject(orders, p, q, shifted):
    a, b = supports(orders, p, q, shifted)
    lift = construction(orders, a, b)
    proof = certify_binomial_distance(lift)["certificate"]
    code = lift.lower(max_sites=48, max_bits=100_000, max_blocks=4)
    return {"lift": lift, "proof": proof, "source": fingerprint(lift), "oracle": oracle.prepare(orders, a, b, code)}


class Observations:
    """Finite aggregates plus the first example of each classification."""
    def __init__(self, data):
        self.data = data
        self.categories = Counter()
        self.producer_usage, self.reader_usage = Counter(), Counter()
        self.producer_ns = self.reader_ns = 0
        self.digest = sha256()
        self.examples = {}
        self.current = None

    def check(self, error, correction, expected, index, *, proof=None):
        lift = self.data["lift"]
        self.current = {"index": index, "error": error, "correction": correction, "expected": expected}
        start = perf_counter_ns()
        out = classify_binomial_residual(lift, proof or self.data["proof"], error, correction=correction, limits=LIMITS)
        self.producer_ns += perf_counter_ns() - start
        self.current["receipt"] = out
        require(out["status"] == "checked", "producer: " + str(out["reason"]))
        start = perf_counter_ns()
        check = check_binomial_residual(lift, out, limits=LIMITS)
        self.reader_ns += perf_counter_ns() - start
        self.current["inspection"] = check
        require(check["status"] == "checked", "reader: " + str(check["reason"]))
        require(out["source"] == check["source"] == self.data["source"]
                and all(out[k] == check[k] == expected[k] for k in FACTS), "physical residual facts differ")
        self.producer_usage.update(out["usage"])
        self.reader_usage.update(check["usage"])
        category = out["classification"]
        self.categories[category] += 1
        self.digest.update((canonical_json([index, error, correction, expected]) + "\n").encode("ascii"))
        if category not in self.examples:
            self.examples[category] = {"index": index, "receipt": out, "inspection": check}
        self.current = None
        return out, check

    def packed(self, x, z, corr, index, *, frame=False, proof=None):
        cx, cz = corr or (0, 0)
        facts = oracle.physical_facts(self.data["oracle"], x ^ cx, z ^ cz, check_frame=frame)
        return self.check(oracle.pauli(x, z), None if corr is None else oracle.pauli(cx, cz), facts, index, proof=proof)

    def report(self):
        return {"trials_verified": sum(self.categories.values()), "classifications": dict(self.categories),
                "producer_usage": dict(self.producer_usage), "reader_usage": dict(self.reader_usage),
                "producer_ns": self.producer_ns, "reader_ns": self.reader_ns, "examples": self.examples,
                "observation_sha256": self.digest.hexdigest(), "unverified_observation": self.current}
