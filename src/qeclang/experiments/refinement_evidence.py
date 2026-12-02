"""Extract and recheck the finite CSS premises used in a threshold comparison."""
from dataclasses import replace

from qeclang.constructions.records import canonical_json
from qeclang.workflow import Program, inspect_run
from qeclang.workflow.json_input import JSONLimitExceeded
from .checked_score import _PROOF_OPS


def threshold_value(threshold):
    if type(threshold) is not int or threshold < 0 or threshold.bit_length() > 4096:
        raise ValueError("threshold must be a nonnegative portable integer")
    return threshold


def predicate(intervals, threshold):
    full = intervals["pauli"]
    if full["lower_bound"] > threshold:
        return "above"
    if full["upper_bound"] <= threshold:
        return "at_or_below"
    return "unresolved"


def intervals(review, outputs, source):
    """Intersect independently established distance outputs sharing this source."""
    result = {}
    for sector in ("x", "z", "pauli"):
        kind = "logical_distance" if sector == "pauli" else "sector_distance"
        matching = [c for c in review["claims"] if c["node"] in outputs and c["source"] == source
                    and c["predicate"] == kind and c["sector"] == sector]
        if not matching:
            raise ValueError("threshold refinement requires checked X, Z and full-distance outputs")
        lo = max(c["lower_bound"] for c in matching)
        hi = min(c["upper_bound"] for c in matching)
        if lo > hi:
            raise ValueError("inconsistent finite interval outputs")
        result[sector] = {"lower_bound": lo, "upper_bound": hi}
    if any(min(result["x"][k], result["z"][k]) != v for k, v in result["pauli"].items()):
        raise ValueError("full-distance endpoints disagree with the selected sector outputs")
    return result


def native_premises(score, review):
    """Select the lightest imported upper and deepest imported exclusion in each sector."""
    output = {s: {"upper_witness": None, "selected_exclusion": None} for s in ("x", "z")}
    nodes = {node["id"]: node["op"] for node in score["program"]["nodes"]}
    for c in review["claims"]:
        if c["source"] != score["source"]:
            raise ValueError("threshold premises must use one CSS presentation")
        op = nodes[c["node"]]
        if ((op, c["predicate"]) not in (("css.import_witness", "distance_upper_bound"),
                                         ("css.import_exclusion", "nontrivial_weight_exclusion"))):
            continue
        entry = output[c["sector"]]
        payload = score["run"]["artifacts"][c["evidence"]]["payload"]
        if op == "css.import_witness":
            old = entry["upper_witness"]
            if old is None or c["bound"] < old["claim"]["distance_upper_bound"]:
                entry["upper_witness"] = payload
        else:
            old = entry["selected_exclusion"]
            if old is None or c["through"] > old["through"]:
                entry["selected_exclusion"] = payload
    bounds = intervals(review, score["program"]["outputs"], score["source"])
    for sector, entry in output.items():
        witness, proof = entry["upper_witness"], entry["selected_exclusion"]
        if (witness is None or witness["claim"]["distance_upper_bound"] != bounds[sector]["upper_bound"]
                or (1 if proof is None else proof["through"] + 1) != bounds[sector]["lower_bound"]):
            raise ValueError("native imported premises must establish the checked starting endpoints")
    return output, bounds


def remaining_inspection(policy, usage):
    counters = usage.get("workflow", {})
    options = {}
    for key, consumed in counters.items():
        if key not in ("artifact_bytes", "validation_work"):
            name = "max_" + key
            options[name] = getattr(policy, name) - consumed
    artifacts = replace(policy.artifacts,
                        max_bytes=policy.artifacts.max_bytes - counters.get("artifact_bytes", 0),
                        max_validation_work=(policy.artifacts.max_validation_work
                                             - counters.get("validation_work", 0)))
    return replace(policy, artifacts=artifacts, **options)


def check_workflow(program, run, score, baseline, policy, usage):
    if not isinstance(program, Program):
        program = Program.from_dict(program)
    first = program.nodes[0] if program.nodes else None
    if (first is None or first.op != "css.literal"
            or canonical_json(first.params["code"]) != canonical_json(score["code"])
            or any(node.op not in _PROOF_OPS for node in program.nodes[1:])):
        raise ValueError("refined workflow must use the baseline literal and native CSS proof operations")
    review = inspect_run(program, run, limits=remaining_inspection(policy, usage))
    cost = review["reader_usage"]
    usage["exclusion_verify_steps"] += cost["exclusion_verify_steps"]
    usage["workflow"] = {k: used + usage.get("workflow", {}).get(k, 0) for k, used in cost.items()}
    if review["status"] == "budget_exhausted":
        raise JSONLimitExceeded(review["reason"])
    if review["status"] != "checked":
        raise ValueError(review["reason"] or "refined workflow did not complete inspection")
    result = intervals(review, program.outputs, score["source"])
    for sector, after in result.items():
        before = baseline[sector]
        if after["lower_bound"] < before["lower_bound"] or after["upper_bound"] > before["upper_bound"]:
            raise ValueError("refined workflow weakened an established sector or full-distance endpoint")
    return result, review
