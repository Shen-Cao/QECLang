"""Historical scheduling and producer-budget checks for retained live comparisons."""
from dataclasses import asdict

from qeclang.constructions.records import canonical_json
from qeclang.workflow.low_weight_payload import BRANCH_SCHEMA
from .checked_score_policy import _ledger
from .refinement_decision import contender_threshold, interval_decision
from .refinement_evidence import remaining_inspection


def _require(condition, message):
    if not condition:
        raise ValueError(f"contender policy: {message}")


def _counter(value, ceiling):
    _require(type(value) is int and 0 <= value <= ceiling, "invalid work counter")
    return value


def _imports(program):
    imports = {}
    for node in program["nodes"]:
        if node["op"] == "css.import_exclusion":
            record = node["params"]["record"]
            key = ("exclusion", record["sector"])
        elif node["op"] == "css.import_witness":
            record = node["params"]["certificate"]
            key = ("upper", record["claim"]["sector"])
        else:
            continue
        _require(key not in imports, "duplicate native premise in the live assessment")
        imports[key] = record
    return imports


def _sector_work(refinement, score, policy, allowance):
    attempts = refinement["attempts"]
    base, threshold = refinement["baseline"], refinement["threshold"]
    remaining = allowance
    _require(type(attempts) is list and len(attempts) <= 2, "invalid sector attempt sequence")
    new = _imports(refinement["program"])
    expected = _imports(score["program"])
    conclusive = base["pauli"]["upper_bound"] <= threshold or base["pauli"]["lower_bound"] > threshold
    _require(bool(attempts) != conclusive, "sector work disagrees with the starting predicate")
    for index, row in enumerate(attempts):
        sector = ("x", "z")[index]
        lo, hi = base[sector]["lower_bound"], base[sector]["upper_bound"]
        through = min(threshold, hi - 1, policy.exclusion_through)
        status = row["status"]
        _require(row["sector"] == sector and type(row["through"]) is int and row["through"] == through
                 and type(row["step_allowance"]) is int and row["step_allowance"] == remaining,
                 "sector, depth or share of the producer budget differs")
        steps = _counter(row["steps"], remaining)
        if through < lo or remaining == 0:
            skip = ("already_excluded" if lo > threshold else "depth_limit") if through < lo else "budget_exhausted"
            _require(status == skip and steps == 0 and row["record_id"] is None,
                     "skipped sector claims work or an incompatible outcome")
        else:
            _require(status in ("found", "excluded", "budget_exhausted", "invalid_evidence"),
                     "a required producer call was skipped")
        remaining -= steps
        if status in ("found", "invalid_evidence"):
            _require(index + 1 == len(attempts), "sector work continued after a terminal response")
        if status in ("found", "excluded"):
            literal = score["code"]
            opposite = literal["hz" if sector == "x" else "hx"]
            n = literal["n"]
            nnz = sum(map(len, opposite))
            floor = n + len(opposite) + nnz
            branch = policy.exclusion_method == "syndrome_branch"
            _require(steps >= floor + (n if branch else 0),
                     "reported production falls below traversal of the checks and sites")
            bits = n * (len(literal["hx"]) + len(literal["hz"]))
            if not branch:
                bits += (3*n + 2*nnz) * max(1, n.bit_length(), len(opposite).bit_length())
            _require(bits <= policy.max_exclusion_bits, "new proof exceeds the producer workspace")
        if refinement["evidence_origin"] != "refinement":
            continue
        if status == "found":
            witness = new["upper", sector]
            _require(lo <= witness["claim"]["distance_upper_bound"] <= through,
                     "new upper witness differs from the requested layer")
            expected["upper", sector] = witness
        elif status == "excluded":
            proof = new["exclusion", sector]
            _require(proof["record_id"] == row["record_id"] and proof["through"] == through
                     and proof["steps"] == steps and (proof["schema"] == BRANCH_SCHEMA) == branch
                     and not proof.get("permutations"), "selected exclusion differs from the charged result")
            count = sum(len(m["generators"] if branch else m) for m in proof["memberships"])
            _require(count <= policy.max_exclusion_indices, "new exclusion exceeds its membership allowance")
            expected["exclusion", sector] = proof
    if len(attempts) == 1:
        _require(attempts[0]["status"] in ("found", "invalid_evidence")
                 or refinement["refinement_status"] == "invalid_evidence", "missing second sector decision")
    _require(expected.keys() == new.keys()
             and all(canonical_json(new[k]) == canonical_json(v) for k, v in expected.items()),
             "joined workflow contains a premise outside the archived score and attempts")
    _require(_counter(refinement["exclusion_steps"], allowance) == allowance - remaining,
             "sector charges disagree with refinement spend")
    if refinement["evidence_origin"] == "refinement":
        n, mx, mz = score["code"]["n"], len(score["code"]["hx"]), len(score["code"]["hz"])
        _ledger(refinement, policy, max(n, mx, mz), n*(mx+mz)+mx*mz)


def _reader_allowances(usage, attempts, policy):
    """Recover the comparison reader's remaining workflow quotas before each call."""
    ceilings = {k: getattr(policy, "max_" + k) for k in (
        "relation_checks", "certificates", "rank_steps", "lift_comparison_units", "row_map_work",
        "exclusion_verify_steps", "interval_transport_work")}
    ceilings.update(artifact_bytes=policy.artifacts.max_bytes, validation_work=policy.artifacts.max_validation_work)
    workflow = usage["workflow"]
    _require(type(workflow) is dict and workflow.keys() <= ceilings.keys(), "unknown workflow charge")
    charged = {k: _counter(v, ceilings[k]) for k, v in workflow.items()}
    _require(type(usage["exclusion_verify_steps"]) is int and
             usage["exclusion_verify_steps"] == charged.get("exclusion_verify_steps", 0),
             "reader verification total differs from the workflow charge")
    for request in reversed(attempts):
        refinement = request["refinement"]
        counters = refinement["reader_usage"]
        _require(type(counters) is dict, "invalid per-call reader charge")
        own = counters.get("workflow", {})
        _require(type(own) is dict and own.keys() <= charged.keys(), "missing aggregate workflow charge")
        for key, amount in own.items():
            charged[key] -= _counter(amount, charged[key])
        remaining = remaining_inspection(policy, {"workflow": charged})
        _require(canonical_json(asdict(remaining)) == canonical_json(refinement["limits"]["inspection"]),
                 "historical inspection allowance differs from the accumulated workflow usage")


def check_contender_policy(receipt, expected_limits):
    """Check scheduling and necessary historical work on an independently read receipt.

    The caller checks the scientific endpoints and binds the subjects to study
    rows. Counters on refused or discarded producer work are historical reports.
    """
    _require(canonical_json(receipt["limits"]) == canonical_json(asdict(expected_limits)),
             "pair limits differ from the remaining study allowance")
    attempts, usage = receipt["attempts"], receipt["usage"]
    _require(type(attempts) is list and len(attempts) == _counter(usage["calls"], expected_limits.max_calls)
             and len(attempts) <= 2, "pair call ledger differs from the attempts")
    spent = _counter(usage["exclusion_steps"], expected_limits.max_exclusion_steps)
    for key, maximum in (("selected_bytes", expected_limits.max_input_bytes),
                         ("affine_steps", expected_limits.affine.max_steps),
                         ("proposal_sites", expected_limits.max_proposal_sites),
                         ("lift_comparison_units", expected_limits.max_lift_comparison_units)):
        _counter(usage[key], maximum)
    _reader_allowances(usage, attempts, expected_limits.assessment.inspection)
    if receipt["status"] != "checked":
        _require(receipt["status"] == "budget_exhausted" and not attempts and spent == 0
                 and receipt["decision"] == "unresolved", "invalid live comparison refusal")
        return
    subjects = receipt["subjects"]
    bounds = {arm: subject["baseline"] for arm, subject in subjects.items()}
    _require(all(bounds.values()) and subjects["incumbent"]["representative_fingerprint"] !=
             subjects["challenger"]["representative_fingerprint"], "a live tie requires two fresh finite scores")
    used = calls = 0
    for arm in ("challenger", "incumbent"):
        left, right = bounds["incumbent"], bounds["challenger"]
        if interval_decision(left, right) != "unresolved" or calls == expected_limits.max_calls:
            break
        threshold = contender_threshold(arm, left, right)
        policy = expected_limits.assessment
        if threshold is None or bounds[arm]["lower_bound"] > policy.exclusion_through:
            continue
        allowance = min(policy.max_exclusion_steps, expected_limits.max_exclusion_steps - used)
        if not allowance:
            break
        _require(calls < len(attempts), "scheduled comparison attempt missing")
        request = attempts[calls]
        calls += 1
        _require(request["arm"] == arm and type(request["threshold"]) is int
                 and request["threshold"] == threshold and type(request["allowance"]) is int
                 and request["allowance"] == allowance, "incorrect arm, threshold or remaining allowance")
        refinement = request["refinement"]
        declared = refinement["limits"]
        for key, value in asdict(policy).items():
            if key != "inspection":
                actual = allowance if key == "max_exclusion_steps" else value
                _require(canonical_json(declared[key]) == canonical_json(actual),
                         f"refinement changed its historical {key} policy")
        if refinement["status"] == "budget_exhausted":
            _require(not refinement["attempts"] and _counter(refinement["exclusion_steps"], allowance) == 0
                     and refinement["result"] is None, "a baseline reader refusal claims producer work")
            break
        _sector_work(refinement, subjects[arm]["score"], policy, allowance)
        used += refinement["exclusion_steps"]
        bounds[arm] = refinement["result"]["pauli"]
    _require(calls == len(attempts) and used == spent, "additional calls or aggregate spend differ")
