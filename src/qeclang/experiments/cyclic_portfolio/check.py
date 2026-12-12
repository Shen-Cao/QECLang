"""Admit portfolio results using the caller's independently bounded workflow reader."""
from dataclasses import fields

from qeclang.analysis.cyclic_quotient.physical import keys, require
from qeclang.constructions.records import to_dict
from qeclang.workflow import CyclicExecutionLimits, InspectionLimits, Program, ProgramLimits, inspect_run
from qeclang.workflow.cyclic.builder import _preflight
from qeclang.workflow.json_input import JSONLimitExceeded, canonical_json, validate_json_data
from qeclang.workflow.low_weight_payload import LowWeightPayloadLimitExceeded
from .graph import _check_graph_size
from .model import DEFAULT_INSPECTION, FACTS, INSPECTION, SCHEMA, CyclicPortfolioLimits, empty
from .physical import PhysicalLimits

_FIELDS = ("schema", "status", "reason", "program", "run", "limits", "attempts", "steps",
           "claim_node", *FACTS)


def _policy(cls, data):
    require(keys(data, tuple(item.name for item in fields(cls))), "invalid historical limit fields")
    return cls(**data)


def _history(row):
    """Check the arithmetic of declared production costs without certifying past execution."""
    require(keys(row, _FIELDS) and row["schema"] == SCHEMA, "invalid cyclic portfolio envelope")
    policy = row["limits"]
    require(keys(policy, ("max_steps", "max_orbit_work", "max_span", "max_layer_steps", "max_probes",
                          "physical", "execution", "program")), "invalid portfolio limits")
    historical = CyclicPortfolioLimits(**{**policy,
        "execution": _policy(CyclicExecutionLimits, policy["execution"]),
        "physical": _policy(PhysicalLimits, policy["physical"]),
        "program": _policy(ProgramLimits, policy["program"])})
    require(type(row["steps"]) is int and 0 <= row["steps"] <= historical.max_steps
            and type(row["attempts"]) is list, "invalid historical production work")
    cost = 0
    for attempt in row["attempts"]:
        require(type(attempt) is dict and type(attempt.get("steps")) is int and attempt["steps"] >= 0
                and type(attempt.get("method")) is str and type(attempt.get("status")) is str
                and "reason" in attempt and (attempt["reason"] is None or type(attempt["reason"]) is str),
                "invalid historical attempt")
        cost += attempt["steps"]
    require(cost == row["steps"], "historical producer steps disagree with attempts")


def _subject(lift, row, policy):
    _preflight(lift, policy, False, base_nodes=2)
    data = row["program"]
    require(keys(data, ("schema", "nodes", "outputs")) and type(data["nodes"]) is list
            and data["nodes"] and type(data["outputs"]) is list, "invalid portfolio proof graph")
    _check_graph_size(data, policy)
    program = Program.from_dict(data, limits=policy)
    require(program.nodes and program.nodes[0].op == "lift.literal"
            and program.nodes[0].params["construction"] == to_dict(lift),
            "portfolio program starts from a different source")
    by_id = {node.id: node for node in program.nodes}
    source = program.nodes[0].id
    require(program.outputs and all(by_id[name].result_type == "cyclic_distance_claim"
                                   and by_id[name].code_id == source for name in program.outputs),
            "portfolio outputs must be cyclic claims on the supplied parent")
    require(type(row["run"]) is dict and row["run"].get("status") in ("completed", "budget_exhausted"),
            "portfolio program has no admissible execution")
    return program


def check_cyclic_portfolio(lift, receipt, *, limits=DEFAULT_INSPECTION, program_limits=ProgramLimits()):
    """Verify scientific claims using the saved graph. Search history is descriptive.

    An execution prefix may be sufficient if a later proof import refused.
    Failure to inspect the saved graph under the reader limits releases no claim.
    """
    if not isinstance(limits, InspectionLimits) or not isinstance(program_limits, ProgramLimits):
        raise TypeError("expected InspectionLimits and ProgramLimits")
    out = dict(schema=INSPECTION, status="invalid_record", reason=None, reader_usage=None,
               inspection_status=None, result_status=None, **empty())
    try:
        validate_json_data(receipt, limits=limits.record)
        _history(receipt)
        if receipt["status"] in ("budget_exhausted", "unsupported"):
            require(all(receipt[k] is None for k in (*FACTS, "claim_node", "program", "run"))
                    and type(receipt["reason"]) is str and receipt["reason"], "refusal contains claims")
            return {**out, "status": "no_evidence", "reason": "no retained cyclic portfolio evidence"}
        program = _subject(lift, receipt, program_limits)
        run = receipt["run"]
        checked = inspect_run(program, run, limits=limits, allow_prefix=True)
        out.update(reader_usage=checked["reader_usage"], inspection_status=checked["status"])
        if checked["status"] == "budget_exhausted":
            raise JSONLimitExceeded(checked["reason"])
        require(checked["status"] in ("checked", "checked_prefix"),
                checked["reason"] or "workflow inspection failed")
        selected = next((name for name in reversed(program.outputs) if name in run["outputs"]), None)
        require(selected and selected == receipt["claim_node"], "portfolio selected an unverified output")
        facts = [claim for claim in checked["claims"] if claim["node"] == selected
                 and claim["predicate"] == "cyclic_distance" and claim["evidence"] == run["outputs"][selected]]
        require(len(facts) == 1, "missing independently verified parent output")
        claim = facts[0]
        require(all(canonical_json(receipt[k]) == canonical_json(claim[k]) for k in ("status", *FACTS)),
                "portfolio summary differs from independently checked evidence")
        reason = receipt["reason"]
        require((type(reason) is str and bool(reason)) if claim["status"] == "bounded" or
                checked["status"] == "checked_prefix" else reason is None, "invalid portfolio reason")
        out.update(status="checked", result_status=claim["status"], claim_node=selected,
                   **{k: claim[k] for k in FACTS})
    except (JSONLimitExceeded, LowWeightPayloadLimitExceeded) as exc:
        out.update(status="budget_exhausted", reason=str(exc))
    except (TypeError, ValueError, KeyError) as exc:
        out.update(reason=str(exc))
    return out
