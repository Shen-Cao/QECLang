"""Reuse verified physical evidence on the exact scalar cyclic construction."""
from qeclang.analysis.certificate_io import presentation_fingerprint


PHYSICAL_OPS = frozenset(("lift.cyclic_exclusion", "lift.cyclic_from_css"))


def required_expansions(program):
    """A physical proof consumer makes its particular lift.css edge mandatory."""
    return {node.inputs[2] for node in program.nodes if node.op in PHYSICAL_OPS}


def validate_inputs(op, args):
    lift, prior, css, proof = args
    if prior.code_id != lift.id or prior.sector != "pauli":
        raise ValueError("cyclic interval must belong to the supplied lift")
    if css.op != "lift.css" or css.inputs != (lift.id,):
        raise ValueError("physical evidence requires a direct lift.css of the supplied lift")
    if proof.code_id != css.id:
        raise ValueError("physical proof is bound to a different CSS node")
    if op == "lift.cyclic_exclusion" and proof.op != "css.import_exclusion":
        raise ValueError("cyclic exclusion requires an independently checked css.import_exclusion")


def bind_expansion(meter, node, css):
    """Remember the checked ordered physical rows once for all consumers of this edge."""
    meter.expansions[node.id] = (node.inputs[0], presentation_fingerprint(css))


def physical_bounds(node, prior, css, proof, meter):
    """Intersect bounds after mandatory expansion and physical proof verification.

    On scalar cyclic lifts, block exchange followed by cyclic inversion
    exchanges X and Z checks, takes stabilizers to stabilizers and preserves
    Hamming weight. Each individual sector minimum is thus the Pauli minimum.
    """
    if meter.expansions.get(node.inputs[2]) != (node.inputs[0], proof["source"]):
        raise ValueError("physical evidence lacks a checked expansion on this source")
    if not prior["k"] or prior["n"] != css.n:
        raise ValueError("physical distance requires matching width and positive logical dimension")
    if node.op == "lift.cyclic_exclusion":
        if proof["status"] != "excluded" or proof["sector"] not in ("x", "z"):
            raise ValueError("expected a complete physical sector exclusion")
        lo, hi = proof["through"] + 1, prior["upper_bound"]
    else:
        if proof["status"] not in ("bounded", "exact") or proof["sector"] not in ("x", "z", "pauli"):
            raise ValueError("expected a physical CSS distance interval")
        lo, hi = proof["lower_bound"], proof["upper_bound"]
    lower, upper = max(lo, prior["lower_bound"]), min(hi, prior["upper_bound"])
    if lower > upper:
        raise ValueError("physical and symbolic distance bounds conflict")
    return lower, upper
