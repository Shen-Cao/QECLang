"""Read individual mutation trials and reassess final incumbents outside the search."""
from collections import Counter
from time import perf_counter_ns

from checked_study_oracle import affine_minimum
from qeclang.constructions.records import digest, from_dict
from qeclang.experiments.cyclic_portfolio import (
    CyclicPortfolioLimits, PhysicalLimits, certify_cyclic_portfolio, check_cyclic_portfolio,
)
from qeclang.experiments.portfolio_study import read_portfolio_trial


READ_BYTES = 8_000_000
REASSESS = CyclicPortfolioLimits(max_steps=4_000_000, physical=PhysicalLimits(
    regions=16, max_region_candidates=511, seed=99991))


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def interval(value):
    return [value["lower_bound"], value["upper_bound"]]


def observations(path, config, summary, audit):
    rows, fresh, distinct = [], [], set()
    for i in range(summary["trials"]):
        row = read_portfolio_trial(path, i, max_bytes=READ_BYTES)
        score, proposal, rep = row["score"], row["proposal"], row["representative"]
        first = row["first_trial"]
        if rep is not None:
            raw = [proposal["a_support"], proposal["b_support"]]
            actual = [[e for e, in rep[s]["entries"][0][0]] for s in ("a", "b")]
            require(actual == affine_minimum(config.lift, raw), "representative differs from exhaustive affine minimum")
            distinct.add(row["representative_fingerprint"])
        receipt = (score or {}).get("receipt")
        attempts = receipt["attempts"] if receipt else ()
        fields = ("trial", "raw_fingerprint", "representative_fingerprint", "proposal", "trial_status", "first_trial")
        item = {k: row[k] for k in fields}
        item.update(
            score_digest=digest(score) if score else None,
            objective=score["objective"] if score else None,
            production_steps=score["production_steps"] if score and first == i else 0,
            allowance=row["effective_production_steps"] if first == i else None,
            status=score["status"] if score else None, reason=(receipt or score or {}).get("reason"),
            assessment=receipt["status"] if receipt else None,
            interval=interval(score["pauli"]) if score and score.get("pauli") else None,
            copies=next((a.get("copies") for a in attempts if a["method"] == "factor"), None),
            stopped=[a["method"] for a in attempts if a["status"] == "budget_exhausted"],
        )
        if first == i:
            fresh.append(item)
        elif first is not None:
            require(item["score_digest"] == rows[first]["score_digest"], "score changed on a representative cache hit")
        rows.append(item)
    eligible = [r for r in fresh if r["objective"] is not None]
    require(len(fresh) == summary["evaluations"] and
            sum(r["production_steps"] for r in fresh) == summary["production_steps"],
            "distinct evaluations do not reproduce the study totals")

    def priority(item):
        k, lo, weight, degree = item["objective"]
        return lo, k, weight, degree, -item["trial"]

    best = max(eligible, key=priority, default=None)
    require(audit["best_parent"] == (best["trial"] if best else None), "final parent differs from checked scores")
    winner = None
    if best:
        original = read_portfolio_trial(path, best["trial"], max_bytes=READ_BYTES)
        winner = {"trial": best["trial"], "source": best["representative_fingerprint"],
                  "interval": best["interval"], "k": best["objective"][0], "copies": best["copies"],
                  "manifest": original["representative"]}
    return {"trials": rows, "distinct_representatives": len(distinct), "scored": len(eligible),
            "exact_scores": sum(r["interval"][0] == r["interval"][1] for r in eligible), "winner": winner}


def totals(rows):
    """Per-arm sums over independently audited streams. Fresh counts exclude cache hits."""
    search, audit_work, workflow = Counter(), Counter(), Counter()
    for row in rows:
        if row["status"] != "checked":
            continue
        search.update(streams=1, scored=row["scored"], exact_scores=row["exact_scores"],
                      distinct_representatives=row["distinct_representatives"], search_ns=row["search_ns"])
        search.update({k: row["summary"][k] for k in ("evaluations", "production_steps", "stored_bytes",
                                                      "representative_cache_hits", "distinct_proposals")})
        audit = row["audit"]["reader_usage"]
        audit_work.update(selected_bytes=audit["selected_bytes"], affine_steps=audit["affine_steps"],
                          audit_ns=row["audit_ns"])
        workflow.update(audit["workflow"])
    return {"search": search, "audit": audit_work, "workflow_verification": workflow}


def reassess(winner):
    """Evaluate a new receipt using a fixed policy, without any study database handle."""
    row = {"kind": "reassessment", "source": winner["source"], "status": "error", "interval": None}
    try:
        lift = from_dict(winner["manifest"])
        start = perf_counter_ns()
        result = row["result"] = certify_cyclic_portfolio(lift, limits=REASSESS)
        row["production_and_execution_ns"] = perf_counter_ns() - start
        start = perf_counter_ns()
        review = row["inspection"] = check_cyclic_portfolio(lift, result)
        row["inspection_ns"] = perf_counter_ns() - start
        require(result["steps"] <= REASSESS.max_steps, "reassessment exceeded producer ceiling")
        if review["status"] == "budget_exhausted" or (review["status"] == "no_evidence" and
                result["status"] in ("budget_exhausted", "unsupported")):
            row.update(status="unresolved", reason=review["reason"])
            return row
        require(review["status"] == "checked" and review["source"] == winner["source"] and
                review["k"] == winner["k"] and review["result_status"] in ("bounded", "exact"),
                "fresh inspection did not recover a finite interval on the selected construction")
        row.update(status="checked", interval=interval(review))
    except Exception as error:
        row.update(reason=f"{type(error).__name__}: {error}"[:4096])
    return row


def measured(winner, assessments):
    if not winner:
        return None
    row = assessments[winner["source"]]
    bound = row["interval"]
    if bound is not None:
        old = winner["interval"]
        require(row["inspection"]["k"] == winner["k"] and max(bound[0], old[0]) <= min(bound[1], old[1]),
                "held-out assessment contradicts the selected representative")
    return {**{k: v for k, v in winner.items() if k != "manifest"}, "reassessed": bound}


def distance_change(auto, control):
    """Strict order uses disjoint reassessed intervals. Delta requires two exact distances."""
    if not auto or not control:
        return "no_incumbent", None
    a, b = auto["reassessed"], control["reassessed"]
    if not a or not b:
        return "unresolved", None
    delta = a[0]-b[0] if a[0] == a[1] and b[0] == b[1] else None
    if a[0] > b[1]:
        return "higher", delta
    if a[1] < b[0]:
        return "lower", delta
    if delta == 0 or auto["source"] == control["source"]:
        return "equal", delta
    return "unresolved", None
