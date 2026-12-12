"""Historical feasibility checks on already inspected portfolio score evidence."""
from collections import defaultdict

from qeclang.analysis.cyclic_quotient.distance.evidence import USAGE
from qeclang.analysis.cyclic_quotient.physical import keys, require
from qeclang.workflow import Program
from qeclang.workflow.budget import CYCLIC_COUNTERS
from qeclang.workflow.json_input import canonical_json
from qeclang.workflow.low_weight_payload import BRANCH_SCHEMA
from ..checked_score_policy import _ledger


_STAGES = ("elementary", "binomial", "factor", "admit_factor", "normalize", "chart",
           "low_weight", "logical", "orbits", "lower", "region", "syndrome_branch")
_IMPORTS = {
    "lift.cyclic_elementary": "elementary", "lift.import_binomial_distance": "binomial",
    "lift.cyclic_component": "admit_factor", "lift.import_cyclic_chart": "chart",
    "lift.import_cyclic_low_weight": "low_weight", "lift.import_cyclic_logical": "logical",
    "lift.import_cyclic_distance": "orbits", "lift.css": "lower",
    "css.import_exclusion": "syndrome_branch",
}
_RULES = ("lift.literal", "lift.cyclic_from_binomial", "lift.cyclic_chart_distance",
          "lift.cyclic_intersection", "lift.cyclic_transport", "css.witness_distance",
          "lift.cyclic_exclusion", "lift.cyclic_from_css", "css.import_witness")
_SUCCESS = {"elementary": "applicable", "binomial": "exact", "admit_factor": "checked",
            "chart": "certified", "lower": "completed"}


def _count(value, maximum, minimum=0):
    return type(value) is int and minimum <= value <= maximum


def _orbit(row, limits, terms):
    require(row["steps"] <= limits.max_orbit_work, "orbit attempt exceeds production cap")
    if row["status"] == "skipped":
        require(row["steps"] in (0, terms), "invalid skipped orbit cost")
        return
    usage = row["usage"]
    require(keys(usage, USAGE) and all(_count(v, 2**63 - 1) for v in usage.values())
            and _count(row["span"], limits.max_span)
            and _count(row["covered_labels"], usage["orbit_steps"]), "invalid orbit accounting")
    cost = sum(usage[k] for k in ("candidates", "algebra_steps", "orbit_steps", "transitions", "state_visits"))
    require(row["steps"] == terms + cost, "orbit work differs from its counters")


def _attempts(lift, receipt, limits):
    order, = lift.a.orders
    sizes = tuple(len(seed.rows[0][0].terms) for seed in (lift.a, lift.b))
    terms = sum(sizes)
    groups = defaultdict(list)
    previous = -1
    for row in receipt["attempts"]:
        method = row["method"]
        require(all(type(v) is int and v >= 0 for k, v in row.items()
                    if k not in ("method", "status", "reason", "stage", "sector", "coordinates", "usage")
                    and v is not None), "invalid numeric production metadata")
        if method == "retain":
            require(row["steps"] == 0, "retention cannot charge production work")
            continue
        stage = _STAGES.index(method)
        require(stage > previous or stage == previous and method in ("logical", "region", "syndrome_branch"),
                "out-of-order or repeated portfolio stage")
        previous = stage
        groups[method].append(row)
    run, physical = limits.execution, limits.physical
    if groups["elementary"]:
        require((1 in sizes or terms == 0) and groups["elementary"][0]["steps"] == terms + 1
                and receipt["steps"] == terms + 1, "invalid elementary work")
    if groups["binomial"]:
        require(sizes == (2, 2) and run.max_lift_comparison_units, "unexpected binomial proof attempt")
    if groups["admit_factor"]:
        require(groups["factor"] and groups["factor"][0]["status"] == "factored",
                "factor verification lacks its production attempt")
        copies = groups["factor"][0]["copies"]
        require(_count(copies, order, 1) and order % copies == 0
                and groups["factor"][0]["steps"] >= terms + 1, "invalid factor accounting")
        if groups["admit_factor"][0]["status"] == "checked":
            require(groups["admit_factor"][0]["steps"] >= terms + 1, "impossible factor check cost")
        if not groups["normalize"]:
            order //= copies
    if groups["chart"] and groups["chart"][0]["status"] == "certified":
        require(groups["chart"][0]["steps"] >= order + terms and order <= run.max_lift_degree
                and terms <= run.max_symbolic_terms, "chart exceeds source or work allowance")
        if run.max_transports and run.max_lift_comparison_units:
            require(groups["admit_factor"] and groups["admit_factor"][0]["status"] == "checked",
                    "missing factor verification before chart production")
    for row in groups["low_weight"]:
        require(row["steps"] <= limits.max_layer_steps and run.max_exclusion_verify_steps,
                "low-weight search outside historical policy")
    require(len(groups["logical"]) <= limits.max_probes, "too many logical probes")
    for row in groups["orbits"]:
        _orbit(row, limits, terms)

    lowered = groups["lower"] and groups["lower"][0]["status"] == "completed"
    if lowered:
        require(2 * order <= min(run.max_axis, physical.max_axis)
                and 5 * order**2 <= min(run.max_matrix_bits, run.max_exclusion_bits, physical.max_matrix_bits)
                and 2 * terms <= run.max_symbolic_terms and 4 <= run.max_blocks
                and groups["lower"][0]["steps"] == order * (6 + 4 * terms + order),
                "impossible physical expansion or work count")
    regions = groups["region"]
    require(len(regions) <= physical.regions and sum(r["steps"] for r in regions) <= physical.max_region_steps,
            "regional count or work exceeds policy")
    for i, row in enumerate(regions):
        require(lowered and _count(row["index"], i, i) and _count(row["candidates"], physical.max_region_candidates)
                and _count(row["region_size"], min(2 * order, physical.max_indices, run.max_exclusion_indices), 1)
                and (not row["steps"] or row["steps"] >= row["region_size"]), "invalid regional attempt")
    for row in groups["syndrome_branch"]:
        require(lowered and _count(row["through"], physical.max_through, 1)
                and _count(row["nodes"], row["steps"])
                and (not row["steps"] or 2 * order <= min(physical.max_indices, run.max_exclusion_indices)),
                "invalid branch depth, index allowance or work")
    return groups, order


def _retained(program, groups, limits, order):
    for node in program["nodes"]:
        op, params = node["op"], node["params"]
        require(op in _IMPORTS or op in _RULES, "unexpected operation in portfolio graph")
        if op in _IMPORTS:
            method = _IMPORTS[op]
            attempts = groups[method]
            require(attempts, "retained proof has no production attempt")
            row = attempts[0]
            if method in _SUCCESS:
                require(row["status"] == _SUCCESS[method], "retained proof has no successful attempt")
        if op == "lift.import_cyclic_chart":
            require(params["certificate"]["order"] == order, "incorrect chart subject order")
        elif op == "lift.cyclic_component":
            require(params["certificate"]["copies"] == groups["factor"][0]["copies"],
                    "inconsistent factor multiplicity")
        elif op == "lift.import_cyclic_low_weight":
            record = params["record"]
            require(row["steps"] == record["chart_steps"] + record["steps"]
                    and row["excluded_through"] == record["excluded_through"]
                    and row["status"] == record["status"], "layer evidence differs from attempt")
        elif op == "lift.import_cyclic_logical":
            record = params["record"]
            require(any(all(r[k] == record[k] and type(r[k]) is type(record[k])
                            for k in ("sector", "coordinates", "steps", "weight", "dual_weight"))
                        for r in attempts), "stored logical has no matching probe")
        elif op == "lift.import_cyclic_distance":
            record = params["record"]
            require(canonical_json(row["usage"]) == canonical_json(record["usage"])
                    and row["status"] == record["status"] and row["covered_labels"] == record["covered_labels"]
                    and record["limits"]["trellis"]["max_span"] == limits.max_span,
                    "orbit evidence differs from attempt")
        elif op == "css.import_witness":
            weight = params["certificate"]["claim"]["distance_upper_bound"]
            require(any(_count(r["upper_bound"], weight, weight)
                        for r in groups["region"] + groups["syndrome_branch"]),
                    "physical witness has no matching attempt")
        elif op == "css.import_exclusion":
            record = params["record"]
            require(record["schema"] == BRANCH_SCHEMA and record["sector"] == "z",
                    "unexpected physical exclusion method")
            indices = 2 * order + sum(len(row["generators"]) for row in record["memberships"])
            require(len(record["permutations"]) == 1
                    and indices <= min(limits.physical.max_indices, limits.execution.max_exclusion_indices)
                    and any(r["status"] == "excluded" and r["through"] == record["through"]
                            and r["nodes"] == record["nodes"] and r["steps"] >= record["steps"]
                            for r in attempts), "physical exclusion has no matching branch")


def check_history(lift, receipt, historical, program_limits, usage):
    groups, order = _attempts(lift, receipt, historical)
    if receipt["run"] is None:
        return
    if program_limits != historical.program:
        try:
            Program.from_dict(receipt["program"], limits=historical.program)
        except ValueError as exc:
            raise ValueError("retained workflow exceeds historical program limits") from exc
    _retained(receipt["program"], groups, historical, order)
    completed, used = _ledger(receipt, historical, 0, 0)
    require(used["artifact_bytes"] == usage["artifact_bytes"], "incorrect stored artifact bytes")
    require(usage["validation_work"] <= historical.execution.max_validation_work,
            "initial portfolio inspection exceeds its validation limit")
    run = receipt["run"]
    terminal = run["trace"][-1]["spent"] if run["status"] != "completed" else {}
    for key in (*CYCLIC_COUNTERS, "lift_comparison_units", "exclusion_verify_steps"):
        require(usage[key] == used[key] - terminal.get(key, 0), "incorrect proof execution charges")
    if any(step["op"] == "lift.css" for step in completed):
        peaks = run["ledger"]["peak_requested"]
        require(peaks["axis"] == 2 * order and peaks["matrix_bits"] == 5 * order**2
                and peaks["blocks"] == 4, "incorrect physical execution peaks")
    if any(step["op"] == "lift.import_binomial_distance" for step in completed):
        require(usage["lift_comparison_units"] <= groups["binomial"][0]["steps"],
                "impossible binomial production cost")
    transports = ("lift.cyclic_transport", "lift.cyclic_exclusion", "lift.cyclic_from_css")
    require(sum(step["op"] in transports for step in completed) == used["transports"] - terminal.get("transports", 0),
            "transport counts disagree with completed steps")
