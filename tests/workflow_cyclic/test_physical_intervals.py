"""Check the sector isometry and interval composition on physical CSS evidence."""
import pytest

from qeclang.analysis.cyclic_quotient import certify_cyclic_quotient
from qeclang.analysis.cyclic_quotient.low_weight import certify_cyclic_low_weight
from qeclang.analysis.low_weight import certify_low_weight
from qeclang.experiments.study import _candidate
from qeclang.workflow import ExecutionLimits, Program, execute, inspect_run
from qeclang.workflow.artifacts import describe
from qeclang.workflow.cyclic.builder import cyclic_program


@pytest.fixture
def intervals():
    lift = _candidate([0, 4, 5], [0, 1, 3, 4], 6)
    code = lift.lower()
    chart = certify_cyclic_quotient(lift)["certificate"]
    low = certify_cyclic_low_weight(lift, chart, through=1)
    assert (low["lower_bound"], low["upper_bound"]) == (2, 3)
    data = cyclic_program(lift, chart, [low])
    nodes = data["nodes"]
    nodes.append(dict(id="packed", op="lift.css", inputs=["source"], params={}))
    for sector in ("x", "z"):
        witness = certify_low_weight(code, sector, 2)["witness"]
        proof = certify_low_weight(code, sector, 1)
        nodes += [
            dict(id="w" + sector, op="css.import_witness", inputs=["packed"], params={"certificate": witness}),
            dict(id="u" + sector, op="css.witness_distance", inputs=["packed", "w" + sector], params={}),
            dict(id="l" + sector, op="css.import_exclusion", inputs=["packed"], params={"record": proof}),
            dict(id="d" + sector, op="css.combine_distance",
                 inputs=["packed", "l" + sector, "w" + sector], params={}),
        ]
    nodes += [
        dict(id="full", op="css.full_distance", inputs=["packed", "dx", "dz"], params={}),
        dict(id="copy", op="css.transport_distance", inputs=["packed", "packed", "full"],
             params={"relation": "permutation", "permutation": list(range(code.n))}),
        dict(id="answer", op="lift.cyclic_from_css", inputs=["source", "join_0", "packed", "ux"], params={}),
    ]
    data["outputs"] = ["answer"]
    return data


@pytest.mark.parametrize("proof,sector", [
    ("ux", "x"), ("uz", "z"), ("dx", "x"), ("dz", "z"), ("full", "pauli"), ("copy", "pauli"),
])
def test_checked_sector_or_pauli_interval_meets_symbolic_bound(intervals, proof, sector):
    intervals["nodes"][-1]["inputs"][-1] = proof
    p = Program.from_dict(intervals)
    limits = ExecutionLimits(max_candidates=0, max_basis_bits=0, max_optional_checks=0)
    run = execute(p, limits=limits, verify_relations=False)
    assert run["status"] == "completed"
    report = inspect_run(p, run)
    assert report["status"] == "checked"
    claims = {c["node"]: c for c in report["claims"]}
    assert (claims["ux"]["lower_bound"], claims["ux"]["upper_bound"]) == (1, 2)
    claim = claims["answer"]
    assert claim["premise_nodes"] == ["source", "join_0", "packed", proof]
    assert (claim["physical_sector"], claim["sector"], claim["distance"]) == (sector, "pauli", 2)
    assert claim["source"] == claims["join_0"]["source"]
    assert claim["physical_source"] == claims[proof]["source"]


def test_open_interval_stays_open_without_the_symbolic_lower_premise(intervals):
    intervals["nodes"][-1]["inputs"][1] = "baseline"
    p = Program.from_dict(intervals)
    claim = inspect_run(p, execute(p))["claims"][-1]
    assert (claim["status"], claim["lower_bound"], claim["upper_bound"]) == ("bounded", 1, 2)


def test_raw_distance_report_is_not_an_interval_premise(intervals):
    intervals["nodes"].insert(-1, dict(id="raw", op="css.distance", inputs=["packed"],
                                      params={"sector": "x", "max_candidates": 0, "max_weight": 0}))
    intervals["nodes"][-1]["inputs"][-1] = "raw"
    with pytest.raises(ValueError, match="input types"):
        Program.from_dict(intervals)


def test_rehashed_css_endpoint_cannot_supply_a_stronger_lower_bound(intervals):
    p = Program.from_dict(intervals)
    run = execute(p)
    step = next(s for s in run["trace"] if s["node"] == "ux")
    old = step["output"]
    payload = run["artifacts"].pop(old)["payload"]
    # A valid exact X interval occurs later in the graph, but this node
    # has only an upper witness and cannot establish that same lower bound.
    altered = describe("distance_claim", {**payload, "lower_bound": 2, "status": "exact"})
    assert altered["digest"] in run["artifacts"]
    step["output"] = run["trace"][-1]["inputs"][3] = altered["digest"]
    result = inspect_run(p, run)
    assert result["status"] == "invalid_record" and result["claims"] == []
