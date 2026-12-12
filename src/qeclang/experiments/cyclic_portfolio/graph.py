"""Accumulate inspectable parent intervals, preserving a valid earlier proof on refusal."""
from collections import Counter

from qeclang.constructions.records import to_dict
from qeclang.workflow import Program
from qeclang.workflow.cyclic.builder import _preflight
from qeclang.workflow.json_input import JSONLimitExceeded
from qeclang.workflow.low_weight_payload import LowWeightPayloadLimitExceeded


def node(name, op, *inputs, **params):
    return dict(id=name, op=op, inputs=list(inputs), params=params)


def _check_graph_size(data, policy):
    """Recognize quota refusals separately from malformed generated instructions."""
    depth, uses = {}, Counter()
    for entry in data["nodes"]:
        refs = entry["inputs"]
        if (type(entry["id"]) is not str or type(refs) is not list
                or any(type(key) is not str or key not in depth for key in refs)):
            raise ValueError("invalid portfolio node or missing prior dependency")
        uses.update(refs)
        depth[entry["id"]] = 1 + max((depth[k] for k in refs), default=0)
        if len(refs) > policy.max_inputs or len(entry["id"]) > policy.max_id_length:
            raise JSONLimitExceeded("portfolio instruction exceeds program argument or identifier limit")
    if (len(depth) > policy.max_nodes or max(depth.values()) > policy.max_depth
            or len(data["outputs"]) > policy.max_outputs or uses.total() > policy.max_edges
            or max(uses.values(), default=0) > policy.max_fanout):
        raise JSONLimitExceeded("portfolio graph exceeds program size or dependency limits")


class EvidenceGraph:
    """A stage publishes its parent result before any later work can fail."""

    def __init__(self, lift, factor, work):
        self.work = work
        self.project = factor is not None and factor["source"] != factor["child"]
        _preflight(lift, work.limits.program, self.project, base_nodes=2)
        self.nodes = [node("source", "lift.literal", construction=to_dict(lift))]
        self.subject = "component" if self.project else "source"
        if self.project:
            self.nodes.append(node(self.subject, "lift.cyclic_component", "source", certificate=factor))
        self.outputs = []
        self.program = None
        self.current = None
        self.lower = self.upper = None
        self.has_css = False

    def _append(self, nodes, lo, hi):
        name = nodes[-1]["id"]
        result = name
        if self.project:
            result = name + "_parent"
            nodes.append(node(result, "lift.cyclic_transport", "source", self.subject, name))
        data = dict(schema="qeclang.program.v1", nodes=self.nodes + nodes, outputs=self.outputs + [result])
        try:
            _check_graph_size(data, self.work.limits.program)
            program = Program.from_dict(data, limits=self.work.limits.program)
        except (JSONLimitExceeded, LowWeightPayloadLimitExceeded) as exc:
            self.work.record("retain", "budget_exhausted", 0, str(exc), stage=name)
            return False
        self.nodes, self.outputs, self.program = data["nodes"], data["outputs"], program
        self.current, self.lower, self.upper = name, lo, hi
        return True

    def elementary(self, free):
        value = 1 if free else None
        return self._append([node("elementary", "lift.cyclic_elementary", self.subject)], value, value)

    def binomial(self, cert):
        distance = cert["claim"]["distance"]
        return self._append([
            node("period", "lift.import_binomial_distance", self.subject, certificate=cert),
            node("binomial", "lift.cyclic_from_binomial", self.subject, "period")], distance, distance)

    def baseline(self, cert):
        sector = cert["sectors"]["z"]
        lo = hi = None
        if cert["claim"]["k"]:
            lo = 1
            hi = sum(int(sector[name], 16).bit_count() for name in ("s_prime", "t_prime"))
        return self._append([
            node("chart", "lift.import_cyclic_chart", self.subject, certificate=cert),
            node("baseline", "lift.cyclic_chart_distance", self.subject, "chart")], lo, hi)

    def improve(self, name, method, proof, lower, upper):
        lo, hi = max(self.lower, lower), min(self.upper, upper)
        if lo > hi:
            raise ArithmeticError("incompatible producer intervals")
        if (lo, hi) == (self.lower, self.upper):
            return
        compact = {k: v for k, v in proof.items() if k != "chart_certificate"}
        self._append([
            node(name+"_proof", "lift.import_cyclic_"+method, self.subject, "chart", record=compact),
            node(name, "lift.cyclic_intersection", self.subject, self.current, name+"_proof")], lo, hi)

    def _physical(self, nodes, lo, hi):
        if not self.has_css:
            nodes.insert(0, node("physical", "lift.css", self.subject))
        if self._append(nodes, lo, hi):
            self.has_css = True

    def physical(self, result):
        witness = result["witness"]
        if witness is not None and not self.work.limits.execution.max_witness_imports:
            self.work.record("retain", "skipped", 0, "witness imports disabled", stage="attained")
        elif witness is not None and witness["claim"]["distance_upper_bound"] < self.upper:
            self._physical([
                node("logical", "css.import_witness", "physical", certificate=witness),
                node("upper", "css.witness_distance", "physical", "logical"),
                node("attained", "lift.cyclic_from_css", self.subject, self.current, "physical", "upper")
            ], self.lower, witness["claim"]["distance_upper_bound"])
        exclusion = result["exclusion"]
        if exclusion is not None and not self.work.limits.execution.max_exclusion_verify_steps:
            self.work.record("retain", "skipped", 0, "exclusion verification disabled", stage="excluded")
        elif exclusion is not None and exclusion["through"] >= self.lower:
            self._physical([
                node("absence", "css.import_exclusion", "physical", record=exclusion),
                node("excluded", "lift.cyclic_exclusion", self.subject, self.current, "physical", "absence")
            ], exclusion["through"] + 1, self.upper)
