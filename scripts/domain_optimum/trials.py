"""Compare inspected maximum-distance intervals with independent references."""
from collections import Counter
from dataclasses import replace
import json

from benchmark_binomial_distance import require
from cyclic_quotient.verification import timed
from domain_optimum.oracle import census
from qeclang.constructions.cyclic_domain import CyclicDivisorSpec
from qeclang.constructions.records import canonical_json
from qeclang.experiments.cyclic_portfolio import CyclicPortfolioLimits
from qeclang.experiments.domain_optimum import (
    DomainSearchLimits, OptimumReaderLimits, check_domain_optimum, check_domain_search, optimize_cyclic_domain,
)


LIMITS = DomainSearchLimits(max_trials=16, max_total_steps=1_000_000, seed=104729,
                            portfolio=CyclicPortfolioLimits(max_steps=150_000))
ONE_REGION = replace(LIMITS, portfolio=replace(LIMITS.portfolio,
                                             physical=replace(LIMITS.portfolio.physical, regions=1)))
READER = OptimumReaderLimits()
FACTS = ("size", "index", "n", "k", "source", "lower_bound", "upper_bound", "maximum",
         "member_lower", "member_upper", "member_distance")


def _measure(row, spec, index, limits):
    result = row["result"] = timed(row, "search", optimize_cyclic_domain, spec, index=index, limits=limits)
    require(result["production_steps"] <= limits.max_total_steps and len(result["trials"]) <= limits.max_trials,
            "historical search work exceeds the protocol")
    require(result["requested_index"] == index and len({t["index"] for t in result["trials"]}) == len(result["trials"])
            and sum(t["steps"] for t in result["trials"]) == result["production_steps"]
            and all(t["steps"] <= t["allowance"] <= limits.portfolio.max_steps for t in result["trials"]),
            "wrong initial index, repeated candidate or inconsistent work totals")
    wire = canonical_json(result)
    row["receipt_bytes"] = len(wire.encode())
    review = row["inspection"] = timed(row, "search_reader", check_domain_search, spec, json.loads(wire),
                                      limits=READER)
    status = result["status"]
    if status in ("budget_exhausted", "no_incumbent", "unavailable"):
        require(result["proof"] is None and review["status"] == "no_evidence" and review["maximum"] is None,
                "a search without a witness acquired a maximum")
        return
    require(review["status"] == "checked" and review["result_status"] == status, "search inspection failed")
    if status == "empty":
        require(result["size"] == review["size"] == 0 and review["maximum"] is None, "false empty claim")
        return
    require(status in ("bounded", "optimal"), "unexpected finite result")
    proof = canonical_json(result["proof"])
    row["proof_bytes"] = len(proof.encode())
    bare = row["proof_inspection"] = timed(row, "proof_reader", check_domain_optimum, spec, json.loads(proof),
                                          limits=READER)
    require(bare["status"] == "checked" and bare["result_status"] == status and
            all(bare[k] == review[k] == result[k] for k in FACTS), "standalone proof differs from search claims")
    lo, hi = review["lower_bound"], review["upper_bound"]
    require(1 <= lo <= hi <= review["n"] and review["k"] > 0, "invalid incumbent or domain interval")
    require((status == "optimal") == (lo == hi) and review["maximum"] == (lo if lo == hi else None),
            "maximum status differs from verified endpoints")
    require(index is None or review["index"] == index, "supplied index changed")


def _compare(row):
    reference, result = row["oracle"], row["result"]
    require(result["size"] == reference["size"], "direct population differs")
    for trial in result["trials"]:
        member = reference["members"][trial["index"]]
        if trial["k"] is not None:
            require(trial["k"] == member["k"], "candidate dimension differs from physical ranks")
        if trial["lower_bound"] is not None:
            require(trial["lower_bound"] <= member["distance"] <= trial["upper_bound"],
                    "candidate interval excludes the physical minimum")
    if not reference["size"]:
        require(result["status"] == "empty", "empty domain not recognized")
    elif reference["no_forced_factor"]:
        require(result["status"] == "unavailable", "unconstrained nonempty seeds claim a forced bound")
    elif reference["maximum"] is None:
        require(result["status"] == "no_incumbent", "domain of zero-dimensional members returned a maximum")
    elif result["status"] in ("optimal", "bounded"):
        m = reference["members"][result["index"]]
        require(m["source"] == result["source"] and m["k"] == result["k"] and m["distance"] is not None,
                "wrong incumbent source or dimension")
        require(result["lower_bound"] == result["member_lower"] <= m["distance"] <= result["member_upper"]
                and reference["maximum"] <= result["upper_bound"],
                "incumbent lower or domain upper contradicts direct physical distances")
        if result["member_distance"] is not None:
            require(m["distance"] == result["member_distance"], "incumbent distance differs from physical minimum")
    else:
        require(result["status"] in ("no_incumbent", "budget_exhausted"), "inconsistent finite population status")


def observe(case, spec, *, inputs=None, reference=None, index=None, limits=LIMITS):
    row = {"kind": "domain", "case": case, "spec": spec.to_dict(), "requested_index": index,
           "status": "error", "nanoseconds": Counter()}
    try:
        _measure(row, spec, index, limits)
        result = row["result"]
        if inputs is not None:
            row["oracle"] = timed(row, "physical_oracle", census, inputs)
            _compare(row)
        elif reference is not None:
            row["reference"] = reference
            require(result["size"] == reference["count"]**2 and result["k"] == reference["reported_k"]
                    and result["source"] == reference["source"],
                    "published source population or selected dimension differs")
            if reference["id"] == "A3":
                require(result["maximum"] == 8, "A3 optimum failed to verify")
            else:
                require(result["status"] == "bounded" and result["upper_bound"] == 22, "A2 ceiling differs")
                if limits == ONE_REGION:
                    require(result["lower_bound"] == 8, "A2 witness did not establish distance eight")
        elif case == "repeated_root":
            require(result["size"] == 255**2 and result["maximum"] == 2, "repeated-root optimum differs")
        elif case == "a3_automatic":
            require(result["size"] == 427**2 and result["status"] in
                    ("optimal", "bounded", "budget_exhausted", "no_incumbent"), "unexpected A3 search outcome")
            if result["status"] in ("optimal", "bounded"):
                require(result["lower_bound"] <= 8 == result["upper_bound"], "automatic interval excludes known optimum")
        row["status"] = "checked"
    except Exception as exc:
        row["reason"] = f"{type(exc).__name__}: {exc}"[:4096]
    return row


def small(case, inputs):
    return observe(case, CyclicDivisorSpec(*inputs[0]), inputs=inputs)
