"""Separate mathematical verification from the historical candidate search."""
from qeclang.analysis.cyclic_quotient.physical import keys, require
from qeclang.constructions.cyclic_domain import CyclicDivisorSpec, check_cyclic_count
from qeclang.workflow.json_input import JSONLimitExceeded, canonical_json, validate_json_data
from .model import SEARCH_SCHEMA, OptimumReaderLimits
from .proof import check_domain_optimum
from .search import SUMMARY


_FIELDS = ("schema", "spec", "requested_index", "status", "reason", "size", "count", "bound",
           "proof", "limits", "production_steps", "trials", *SUMMARY)


def _counter(value):
    return type(value) is int and 0 <= value < 2**63


def _history(row):
    policy = row["limits"]
    require(type(policy) is dict and _counter(policy.get("max_trials"))
            and _counter(policy.get("max_total_steps")) and type(policy.get("portfolio")) is dict
            and _counter(policy["portfolio"].get("max_steps")), "invalid search ceilings")
    trials = row["trials"]
    requested = row["requested_index"]
    require(requested is None or type(requested) is int and requested >= 0, "invalid requested index")
    require(type(trials) is list and len(trials) <= policy["max_trials"], "invalid trial count")
    seen, total = set(), 0
    for trial in trials:
        require(type(trial) is dict and type(trial.get("index")) is int
                and type(row["size"]) is int and 0 <= trial["index"] < row["size"]
                and trial["index"] not in seen and (requested is None or trial["index"] == requested),
                "invalid, repeated or unrequested trial index")
        seen.add(trial["index"])
        cap = min(policy["max_total_steps"] - total, policy["portfolio"]["max_steps"])
        require(_counter(trial.get("allowance")) and trial["allowance"] == cap
                and _counter(trial.get("steps")) and trial["steps"] <= cap,
                "inconsistent per-trial work allowance")
        total += trial["steps"]
    require(_counter(row["production_steps"]) and row["production_steps"] == total,
            "reported production work differs from the sum of trials")
    return seen


def _selected(row, review):
    proof = row["proof"]
    require(row["status"] == review["result_status"] and all(
        canonical_json(row[k]) == canonical_json(review[k]) for k in ("size", *SUMMARY)),
        "search result differs from its optimum proof")
    require(canonical_json(row["bound"]) == canonical_json(proof["bound"]),
            "search and proof contain different domain ceilings")
    count = row["count"]
    require(type(count) is dict and count.get("status") == "counted" and all(
        k in count and canonical_json(count[k]) == canonical_json(proof["choice"][k])
        for k in ("spec", "limits", "steps", "count_a", "count_b", "size", "dimension_floor")),
        "search population differs from the indexed proof")
    selected = next(trial for trial in row["trials"] if trial["index"] == review["index"])
    member = proof["portfolio"]
    require(selected.get("admission") == review["result_status"] and all(
        k in selected and canonical_json(selected[k]) == canonical_json(member[k])
        for k in ("status", "steps", "lower_bound", "upper_bound", "k")),
        "selected trial differs from the submitted portfolio")


def check_domain_search(spec, receipt, *, limits=OptimumReaderLimits()):
    """Inspect the selected proof or an empty-domain count without replaying proposals.

    The declared indices and charges must reconcile. The unretained trial
    histories, the randomness of the draw and the best-of-stream selection
    remain producer reports. An optimum needs only one matching pair of bounds.
    """
    if not isinstance(spec, CyclicDivisorSpec) or not isinstance(limits, OptimumReaderLimits):
        raise TypeError("expected CyclicDivisorSpec and OptimumReaderLimits")
    out = dict(schema="qeclang.cyclic_domain_search_inspection.v1", status="invalid_record",
               reason=None, result_status=None, history_verified=False, reader_usage={},
               size=None, **dict.fromkeys(SUMMARY))
    try:
        validate_json_data(receipt, limits=limits.wire)
        require(keys(receipt, _FIELDS) and receipt["schema"] == SEARCH_SCHEMA
                and CyclicDivisorSpec.from_dict(receipt["spec"]) == spec,
                "unexpected domain or search envelope")
        seen = _history(receipt)
        if receipt["proof"] is None:
            require(all(receipt[k] is None for k in SUMMARY), "unsupported search carries a member claim")
            if receipt["status"] != "empty":
                require(receipt["status"] in ("budget_exhausted", "unavailable", "no_incumbent"),
                        "missing optimality proof")
                return {**out, "status": "no_evidence", "reason": "no checked member retained"}
            require(not seen and type(receipt["size"]) is int and receipt["size"] == 0
                    and receipt["bound"] is None, "empty search carries trial results")
            count = check_cyclic_count(spec, receipt["count"], limits=limits.domain)
            out["reader_usage"] = {"count_steps": count["steps"]}
            if count["status"] == "budget_exhausted":
                raise JSONLimitExceeded(count["reason"])
            require(count["status"] == "checked" and count["size"] == 0, "domain emptiness not established")
            return {**out, "status": "checked", "result_status": "empty", "size": 0}

        review = check_domain_optimum(spec, receipt["proof"], limits=limits)
        out["reader_usage"] = review["reader_usage"]
        if review["status"] == "budget_exhausted":
            raise JSONLimitExceeded(review["reason"])
        require(review["status"] == "checked" and review["index"] in seen,
                review["reason"] or "selected proof lacks a trial")
        _selected(receipt, review)
        out.update(status="checked", result_status=review["result_status"],
                   **{k: review[k] for k in ("size", *SUMMARY)})
    except JSONLimitExceeded as exc:
        out.update(status="budget_exhausted", reason=str(exc))
    except (KeyError, TypeError, ValueError) as exc:
        out.update(reason=str(exc))
    return out
