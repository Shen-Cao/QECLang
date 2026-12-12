"""Closed operation signatures and static parameter/type refinements.

This module checks finite data and nominal provenance only. Code admission,
row identities, witness parity and exclusion mathematics remain runtime duties.
"""
from dataclasses import dataclass, fields
import re
from types import MappingProxyType

from .json_input import JSONLimits, integer as _integer
from .low_weight_payload import BRANCH_SCHEMA, exclusion_payload, membership_rows_fit, permutation_entries
from .lift_types import construction_limits, validate_lift_literal, validate_parameter_request

_CYCLIC = MappingProxyType({
    "lift.import_cyclic_chart": (("lift",), "cyclic_chart"),
    "lift.import_cyclic_low_weight": (("lift", "cyclic_chart"), "cyclic_distance_claim"),
    "lift.import_cyclic_logical": (("lift", "cyclic_chart"), "cyclic_distance_claim"),
    "lift.import_cyclic_distance": (("lift", "cyclic_chart"), "cyclic_distance_claim"),
    "lift.cyclic_chart_distance": (("lift", "cyclic_chart"), "cyclic_distance_claim"),
    "lift.cyclic_elementary": (("lift",), "cyclic_distance_claim"),
    "lift.cyclic_from_binomial": (("lift", "structural_distance"), "cyclic_distance_claim"),
    "lift.cyclic_intersection": (("lift", "cyclic_distance_claim", "cyclic_distance_claim"),
                                 "cyclic_distance_claim"),
    "lift.cyclic_transport": (("lift", "lift", "cyclic_distance_claim"), "cyclic_distance_claim"),
    "lift.cyclic_exclusion": (("lift", "cyclic_distance_claim", "css", "exclusion"),
                              "cyclic_distance_claim"),
    "lift.cyclic_from_css": (("lift", "cyclic_distance_claim", "css", "distance_claim"),
                             "cyclic_distance_claim"),
})

_SIGNATURES = MappingProxyType({
    **_CYCLIC,
    "lift.literal": ((), "lift"),
    "lift.cyclic_component": (("lift",), "lift"),
    "lift.parameters": (("lift",), "parameters"),
    "lift.import_binomial_distance": (("lift",), "structural_distance"),
    "lift.css": (("lift",), "css"),
    "css.literal": ((), "css"),
    "css.chain": (("css",), "chain"),
    "chain.css": (("chain",), "css"),
    "css.sparse": (("css",), "sparse_css"),
    "sparse.css": (("sparse_css",), "css"),
    "css.permute": (("css",), "css"),
    "css.distance": (("css",), "distance"),
    "css.memory_pair": (("css", "css"), "memory_pair"),
    "css.import_memory_pair": (("css", "css"), "memory_pair"),
    "css.witness": (("css", "distance"), "witness"),
    "css.transport": (("css", "css", "witness"), "witness"),
    "css.import_witness": (("css",), "witness"),
    "css.rebase_witness": (("css", "css", "witness"), "witness"),
    "css.exclude": (("css",), "exclusion"),
    "css.exclude_sparse": (("css",), "exclusion"),
    "css.combine_distance": (("css", "exclusion", "witness"), "distance_claim"),
    "css.witness_distance": (("css", "witness"), "distance_claim"),
    "css.full_distance": (("css", "distance_claim", "distance_claim"), "distance_claim"),
    "css.import_exclusion": (("css",), "exclusion"),
    "css.transport_distance": (("css", "css", "distance_claim"), "distance_claim"),
})
_ID = re.compile(r"[A-Za-z_][A-Za-z0-9_.-]*\Z")
_DIGEST = re.compile(r"[0-9a-f]{64}\Z")
_WORD = re.compile(r"0x(?:0|[1-9a-f][0-9a-f]*)\Z")


def operation_signature(op):
    if type(op) is not str or op not in _SIGNATURES:
        raise ValueError("unsupported workflow operation")
    return _SIGNATURES[op]


def require_fields(value, required, optional=()):
    if type(value) is not dict or not set(required) <= value.keys() or value.keys() - set(required) - set(optional):
        raise ValueError(f"expected fields {tuple(required)} with optional {tuple(optional)}")


def identifier(value, limits):
    if type(value) is not str or len(value) > limits.max_id_length or _ID.fullmatch(value) is None:
        raise ValueError("node references require bounded ASCII identifiers")
    return value


def _literal(data, limits):
    require_fields(data, ("schema", "kind", "n", "hx", "hz"), ("name",))
    if data["schema"] != "qeclang.code.v1" or data["kind"] != "css":
        raise ValueError("css.literal requires a qeclang.code.v1 CSS record")
    n = _integer(data["n"], "literal n", maximum=limits.max_qubits)
    if "name" in data and type(data["name"]) is not str:
        raise ValueError("literal name must be a string")
    checks = 0
    for key in ("hx", "hz"):
        rows = data[key]
        if type(rows) is not list:
            raise ValueError("literal checks must be lists of supports")
        checks += len(rows)
        if checks > limits.max_checks:
            raise ValueError("literal check count exceeds max_checks")
        for support in rows:
            if type(support) is not list or len(support) > n:
                raise ValueError("literal support must be a list of distinct sites")
            seen = set()
            for site in support:
                _integer(site, "literal site")
                if site >= n or site in seen:
                    raise ValueError("literal support contains an out-of-range or repeated site")
                seen.add(site)
    return n


def _permutation(value, n):
    if type(value) is not list or len(value) != n:
        raise ValueError("permutation must contain every physical site")
    seen = set()
    for site in value:
        _integer(site, "permutation site")
        if site >= n or site in seen:
            raise ValueError("permutation must be a bijection")
        seen.add(site)


def _origin(value, limits):
    require_fields(value, ("bundle_id", "node"))
    if type(value["bundle_id"]) is not str or _DIGEST.fullmatch(value["bundle_id"]) is None:
        raise ValueError("origin bundle_id must be a lowercase SHA-256 digest")
    identifier(value["node"], limits)


def _imported_witness(params, n, limits):
    """Check certificate/origin syntax without source hashing or Pauli parity."""
    require_fields(params, ("certificate",), ("origin",))
    record = params["certificate"]
    require_fields(record, ("schema", "source", "kind", "claim", "certificate"))
    if record["schema"] != "qeclang.certificate.v1" or record["kind"] != "css_logical":
        raise ValueError("imported witness must be a qeclang.certificate.v1 CSS logical record")
    if type(record["source"]) is not str or _DIGEST.fullmatch(record["source"]) is None:
        raise ValueError("certificate source must be a lowercase SHA-256 digest")
    certificate, claim = record["certificate"], record["claim"]
    require_fields(certificate, ("sector", "operator", "dual", "weight"))
    require_fields(claim, ("distance_upper_bound", "sector"))
    sector = certificate["sector"]
    if sector not in ("x", "z") or claim["sector"] != sector:
        raise ValueError("certificate and claim must have the same CSS sector")
    weight = _integer(certificate["weight"], "certificate weight", maximum=n)
    upper = _integer(claim["distance_upper_bound"], "distance_upper_bound", maximum=n)
    if weight == 0 or upper != weight:
        raise ValueError("certificate and claim must have the same positive weight")
    for key in ("operator", "dual"):
        value = certificate[key]
        if (type(value) is not str or len(value) > max(1, (n+3)//4) + 2
                or _WORD.fullmatch(value) is None or int(value, 16).bit_length() > n):
            raise ValueError("certificate words must be canonical hexadecimal within physical width")
    if "origin" in params:
        _origin(params["origin"], limits)
    return sector


def _imported_exclusion(params, source, limits):
    """Admit bounded coefficient syntax, not exclusion or source-ID mathematics."""
    require_fields(params, ("record",), ("origin",))
    record = params["record"]
    admission = JSONLimits(**{item.name: getattr(limits, item.name) for item in fields(JSONLimits)})
    exclusion_payload(record, limits=admission)
    if record["status"] != "excluded":
        raise ValueError("css.import_exclusion requires an excluded-only record")
    branch = record["schema"] == BRANCH_SCHEMA
    if branch:
        permutation_entries(record["permutations"], width=source.n, max_indices=limits.max_map_entries)
    elif not membership_rows_fit(source.n, record["through"], len(record["memberships"])):
        raise ValueError("membership row count exceeds the bound for this physical width and weight range")
    count = source.mx if record["sector"] == "x" else source.mz
    for entry in record["memberships"]:
        if branch and int(entry["operator"], 16).bit_length() > source.n:
            raise ValueError("branch operator exceeds source physical width")
        support = entry["generators"] if branch else entry
        if len(support) > count or any(index >= count for index in support):
            raise ValueError("membership index exceeds original same-sector check count")
    if "origin" in params:
        _origin(params["origin"], limits)
    return record["sector"]


def _distance_relation(params, source, target, limits):
    if type(params) is not dict:
        raise ValueError("distance transport parameters must be an object")
    if params.get("relation") == "permutation":
        require_fields(params, ("relation", "permutation"))
        _permutation(params["permutation"], source.n)
        if (source.mx, source.mz) != (target.mx, target.mz):
            raise ValueError("permutation transport requires matching retained check counts")
    elif params.get("relation") == "generator_spaces":
        from .row_equivalence import validate_map_supports
        require_fields(params, ("relation", "maps"))
        validate_map_supports(params["maps"], (source.mx, source.mz), (target.mx, target.mz),
                              max_rows=limits.max_payload_items, max_indices=limits.max_map_entries)
    else:
        raise ValueError("distance transport relation must be permutation or generator_spaces")


@dataclass(frozen=True)
class NodeType:
    result_type: str
    n: int
    mx: int
    mz: int
    code_id: str | None
    sector: str | None
    _scalar_cyclic: bool = False
    _declared_chart_k: int | None = None


def derive_node_type(op, args, params, limits):
    """Refine a closed operation's type from prior typed nodes and finite params."""
    expected, result_type = operation_signature(op)
    if tuple(arg.result_type for arg in args) != expected:
        raise ValueError(f"input types do not match {op}: expected {expected}")
    code_id = sector = None
    scalar_cyclic, declared_chart_k = False, None
    n = args[0].n if args else 0
    mx = args[0].mx if args else 0
    mz = args[0].mz if args else 0
    if op == "lift.literal":
        require_fields(params, ("construction",))
        shape = validate_lift_literal(params["construction"], limits=construction_limits(limits))
        n, mx, mz = shape.n, shape.x_checks, shape.z_checks
        scalar_cyclic = len(shape.orders) == 1 and shape.a_shape == shape.b_shape == (1, 1)
    elif op == "lift.cyclic_component":
        from .cyclic.syntax import scalar
        from .cyclic_component import static_shape
        require_fields(params, ("certificate",))
        scalar(args[0])
        n, mx, mz = static_shape(params["certificate"], args[0], limits)
        scalar_cyclic = True
    elif op in _CYCLIC:
        from .cyclic.syntax import validate_operation
        code_id, sector = validate_operation(op, args, params)
        if result_type == "cyclic_chart":
            declared_chart_k = params["certificate"]["claim"]["k"]
    elif op == "lift.parameters":
        validate_parameter_request(params)
        code_id = args[0].id
    elif op == "lift.import_binomial_distance":
        from .binomial_proof import admit_certificate
        require_fields(params, ("certificate",))
        certificate = admit_certificate(params["certificate"], limits.max_integer_bits)
        if certificate["claim"]["n"] != n:
            raise ValueError("structural distance claim has a different construction blocklength")
        code_id, sector = args[0].id, "pauli"
    elif op == "css.literal":
        require_fields(params, ("code",))
        n = _literal(params["code"], limits)
        mx, mz = len(params["code"]["hx"]), len(params["code"]["hz"])
    elif op in ("css.memory_pair", "css.import_memory_pair"):
        from .memory_payload import validate_memory_operation
        validate_memory_operation(op, args, params, limits)
    elif op in ("css.permute", "css.transport"):
        require_fields(params, ("permutation",))
        _permutation(params["permutation"], n)
        if op == "css.transport":
            if args[1].n != n or args[2].code_id != args[0].id:
                raise ValueError("transport requires equal dimensions and a witness bound to its source CSS node")
            code_id, sector = args[1].id, args[2].sector
            mx, mz = args[1].mx, args[1].mz
    elif op == "css.import_witness":
        sector = _imported_witness(params, n, limits)
        code_id = args[0].id
    elif op == "css.rebase_witness":
        from .row_equivalence import validate_map_supports
        target, witness = args[1], args[2]
        if target.n != n or witness.code_id != args[0].id:
            raise ValueError("rebasing requires equal physical widths and a source-bound witness")
        validate_map_supports(params, (mx, mz), (target.mx, target.mz),
                              max_rows=limits.max_payload_items, max_indices=limits.max_map_entries)
        code_id, sector, mx, mz = args[1].id, witness.sector, target.mx, target.mz
    elif op in ("css.exclude", "css.exclude_sparse"):
        require_fields(params, ("sector", "through", "max_steps"), ("permutations",) if op == "css.exclude_sparse" else ())
        if op == "css.exclude_sparse":
            permutation_entries(params.get("permutations", []), width=n, max_indices=limits.max_map_entries)
        if params["sector"] not in ("x", "z"):
            raise ValueError("exclusion sector must be x or z")
        _integer(params["through"], "through")
        if params["through"] < 1:
            raise ValueError("through must be positive")
        _integer(params["max_steps"], "max_steps")
        code_id, sector = args[0].id, params["sector"]
    elif op == "css.import_exclusion":
        sector = _imported_exclusion(params, args[0], limits)
        code_id = args[0].id
    elif op == "css.transport_distance":
        source, target, claim = args
        if source.n != target.n or claim.code_id != source.id:
            raise ValueError("distance transport requires equal physical widths and a source-bound claim")
        if claim.sector not in ("x", "z", "pauli"):
            raise ValueError("distance transport requires an instance sector or full-distance claim")
        _distance_relation(params, source, target, limits)
        code_id, sector, mx, mz = target.id, claim.sector, target.mx, target.mz
    elif op == "css.combine_distance":
        require_fields(params, ())
        exclusion, witness = args[1], args[2]
        if exclusion.code_id != args[0].id or witness.code_id != args[0].id:
            raise ValueError("exclusion and witness must be bound to the supplied CSS node")
        if exclusion.sector != witness.sector:
            raise ValueError("exclusion and witness sectors must agree")
        code_id, sector = args[0].id, exclusion.sector
    elif op == "css.witness_distance":
        require_fields(params, ())
        witness = args[1]
        if witness.code_id != args[0].id or witness.sector not in ("x", "z"):
            raise ValueError("witness distance requires a source-bound CSS sector witness")
        code_id, sector = args[0].id, witness.sector
    elif op == "css.full_distance":
        require_fields(params, ())
        first, second = args[1], args[2]
        if first.code_id != args[0].id or second.code_id != args[0].id:
            raise ValueError("sector distance claims must be bound to the supplied CSS node")
        if {first.sector, second.sector} != {"x", "z"}:
            raise ValueError("full distance requires one x and one z claim")
        code_id, sector = args[0].id, "pauli"
    elif op == "css.distance":
        require_fields(params, ("sector", "max_weight", "max_candidates"))
        if params["sector"] not in ("x", "z"):
            raise ValueError("distance sector must be x or z")
        _integer(params["max_weight"], "max_weight")
        _integer(params["max_candidates"], "max_candidates")
        code_id, sector = args[0].id, params["sector"]
    elif op == "css.witness":
        require_fields(params, ())
        if args[1].code_id != args[0].id:
            raise ValueError("distance evidence is bound to a different CSS node")
        code_id, sector = args[0].id, args[1].sector
    else:
        require_fields(params, ())
    return NodeType(result_type, n, mx, mz, code_id, sector, scalar_cyclic, declared_chart_k)


__all__ = ["NodeType", "operation_signature", "derive_node_type", "require_fields", "identifier"]
