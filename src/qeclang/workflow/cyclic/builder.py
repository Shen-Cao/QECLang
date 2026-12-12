"""Build executable evidence programs from existing standalone cyclic proofs."""
from qeclang.analysis.cyclic_quotient.distance.model import SCHEMA as DISTANCE
from qeclang.analysis.cyclic_quotient.logical import SCHEMA as LOGICAL, TRANSLATE_SCHEMA
from qeclang.analysis.cyclic_quotient.low_weight.model import SCHEMA as LOW_WEIGHT
from qeclang.constructions import LiftedProduct
from qeclang.constructions.records import to_dict
from ..json_input import JSONLimitExceeded, JSONLimits, canonical_json, measure_json_data
from ..program import Program, ProgramLimits

_IMPORTS = {
    DISTANCE: "lift.import_cyclic_distance",
    LOW_WEIGHT: "lift.import_cyclic_low_weight",
    LOGICAL: "lift.import_cyclic_logical",
    TRANSLATE_SCHEMA: "lift.import_cyclic_logical",
}


def _preflight(lift, limits, factor, *, base_nodes=3):
    if (not isinstance(lift, LiftedProduct) or len(lift.a.orders) != 1
            or lift.a.shape != (1, 1) or lift.b.shape != (1, 1)):
        raise ValueError("cyclic program requires scalar seeds over one cyclic factor")
    if limits.max_nodes < base_nodes + (2 if factor else 0):
        raise JSONLimitExceeded("cyclic proof program exceeds max_nodes")
    order, = lift.a.orders
    if (order.bit_length() > limits.max_integer_bits or
            order > min(limits.max_group_size, limits.max_cyclic_order, limits.max_symbolic_sites // 2)):
        raise JSONLimitExceeded("cyclic source exceeds symbolic order or width limits")
    terms = sum(len(seed.rows[0][0].terms) for seed in (lift.a, lift.b))
    if (min(limits.max_group_factors, limits.max_seed_axis) < 1 or limits.max_seed_entries < 2
            or terms > min(limits.max_seed_terms, limits.max_payload_items // 2, limits.max_bytes // 3)):
        raise JSONLimitExceeded("cyclic source exceeds symbolic seed limits")


def cyclic_program(lift, chart_certificate, records=(), *, component_certificate=None,
                   limits=ProgramLimits()):
    """Return data-only IR for a chart and zero or more complete standalone receipts.

    With a factor certificate, supply the parent lift and proofs for its normalized
    component. Generated imports share one copy of the chart. The result is parsed
    and detached before return. Verification is mandatory at execution and inspection.
    """
    if not isinstance(limits, ProgramLimits):
        raise TypeError("expected ProgramLimits")
    _preflight(lift, limits, component_certificate is not None)
    policy = JSONLimits(max_bytes=limits.max_bytes, max_integer_bits=limits.max_integer_bits,
                        max_payload_items=limits.max_payload_items, max_payload_depth=limits.max_payload_depth,
                        max_string_length=limits.max_string_length)
    nodes = []
    space = limits.max_bytes

    def emit(name, op, inputs, **params):
        nonlocal space
        if len(nodes) >= limits.max_nodes:
            raise JSONLimitExceeded("cyclic proof program exceeds max_nodes")
        node = dict(id=name, op=op, inputs=inputs, params=params)
        space -= measure_json_data(node, limits=policy)
        if space < 0:
            raise JSONLimitExceeded("cyclic proof nodes exceed program byte allowance")
        nodes.append(node)
        return name

    parent = emit("source", "lift.literal", [], construction=to_dict(lift))
    subject = parent
    if component_certificate is not None:
        subject = emit("component", "lift.cyclic_component", [parent], certificate=component_certificate)
    chart = emit("chart", "lift.import_cyclic_chart", [subject], certificate=chart_certificate)
    current = emit("baseline", "lift.cyclic_chart_distance", [subject, chart])
    chart_json = canonical_json(chart_certificate)
    for i, receipt in enumerate(records):
        measure_json_data(receipt, limits=policy)
        if (type(receipt) is not dict or type(receipt.get("schema")) is not str
                or receipt["schema"] not in _IMPORTS):
            raise ValueError("unsupported standalone cyclic evidence")
        if canonical_json(receipt.get("chart_certificate")) != chart_json:
            raise ValueError("cyclic evidence requires the same canonical chart")
        compact = {k: v for k, v in receipt.items() if k != "chart_certificate"}
        proof = emit(f"proof_{i}", _IMPORTS[receipt["schema"]], [subject, chart], record=compact)
        current = emit(f"join_{i}", "lift.cyclic_intersection", [subject, current, proof])
    if component_certificate is not None:
        current = emit("transport", "lift.cyclic_transport", [parent, subject, current])
    return Program.from_dict({"schema": "qeclang.program.v1", "nodes": nodes,
                              "outputs": [current]}, limits=limits).to_dict()
