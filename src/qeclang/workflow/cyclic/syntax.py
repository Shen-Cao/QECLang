"""Nominal source bindings and finite syntax for compact cyclic proof imports."""
from qeclang.analysis.cyclic_quotient.distance.evidence import envelope
from qeclang.analysis.cyclic_quotient.logical import SCHEMA as LOGICAL, TRANSLATE_SCHEMA
from qeclang.analysis.cyclic_quotient.low_weight.check import _metadata as layer_metadata
from qeclang.analysis.cyclic_quotient.low_weight.model import CyclicLowWeightLimits
from qeclang.analysis.cyclic_quotient.model import CyclicQuotientLimits
from qeclang.analysis.cyclic_quotient.physical import metadata
from qeclang.analysis.cyclic_quotient.trellis.evidence import validate_envelope
from ..json_input import integer
from ..signatures import require_fields
from .payload import dimensions, interval, source, validate_chart, word
from .physical import PHYSICAL_OPS, validate_inputs


def scalar(lift):
    if not (lift.n == 2 * lift.mx == 2 * lift.mz and lift.mx > 0):
        raise ValueError("cyclic proof requires scalar two-block axes")
    if not lift._scalar_cyclic:
        raise ValueError("cyclic proof requires scalar seeds over one cyclic factor")


def _coordinates(pair, k):
    if type(pair) is not list or len(pair) != 2 or pair == ["0x0", "0x0"]:
        raise ValueError("expected a nonzero cyclic coordinate pair")
    for text in pair:
        word(text, k // 2)


def _sites(sites, weight, n):
    if type(sites) is not list or not 1 <= integer(weight, "weight") == len(sites) <= n:
        raise ValueError("cyclic witness weight differs from support length")
    previous = -1
    for index in sites:
        if not previous < integer(index, "site") < n:
            raise ValueError("cyclic support sites must be strictly increasing and in range")
        previous = index


def _logical(record, n, k):
    translated = record.get("schema") == TRANSLATE_SCHEMA
    extra = ("boundary_multiplier",) if translated else ()
    require_fields(record, ("schema", "status", "source", "sector", "coordinates", "operator",
                            "dual", "weight", "dual_weight", "steps", "limits", "reason", *extra))
    if ((not translated and record["schema"] != LOGICAL) or record["status"] != "logical"
            or record["sector"] not in ("x", "z") or record["reason"] is not None):
        raise ValueError("expected a successful cyclic logical witness")
    metadata(record, CyclicQuotientLimits())
    _coordinates(record["coordinates"], k)
    if translated:
        word(record["boundary_multiplier"], (n - k) // 2)
    _sites(record["operator"], record["weight"], n)
    _sites(record["dual"], record["dual_weight"], n)


def _layers(record, n, k):
    historical = layer_metadata(_compact(record), CyclicLowWeightLimits())
    if historical is None:
        raise ValueError("expected retained cyclic low-weight evidence")
    dimensions(record)
    if (record["n"], record["k"]) != (n, k):
        raise ValueError("cyclic exclusion dimensions differ from chart")
    interval(record, n, k, distance=True)
    proof = record["proof"]
    require_fields(proof, ("layers", "witness"))
    layers, witness = proof["layers"], proof["witness"]
    if (type(layers) is not list or len(layers) != record["excluded_through"]
            or any(type(layer) is not list for layer in layers)
            or sum(map(len, layers)) + int(witness is not None) > historical.max_obligations):
        raise ValueError("invalid cyclic exclusion layers")
    if not k and (layers or witness is not None):
        raise ValueError("zero-dimensional chart cannot have exclusion evidence")
    if k and record["lower_bound"] != len(layers) + 1:
        raise ValueError("cyclic lower bound differs from excluded weights")
    for weight, layer in enumerate(layers, 1):
        for row in layer:
            require_fields(row, ("sites", "multiplier"))
            _sites(row["sites"], weight, n)
            word(row["multiplier"], (n - k) // 2)
    if witness is not None:
        require_fields(witness, ("sites", "multiplier", "coordinates"))
        if record["status"] != "exact" or record["distance"] > record["through"]:
            raise ValueError("unexpected cyclic low-weight witness")
        _sites(witness["sites"], record["distance"], n)
        _coordinates(witness["coordinates"], k)
        word(witness["multiplier"], (n - k) // 2)


def _geometry(value, order):
    if value is None:
        return
    require_fields(value, ("offsets", "spans", "memory", "input_bits"))
    for name in ("offsets", "spans"):
        if type(value[name]) is not list or len(value[name]) != 2:
            raise ValueError("expected one cyclic position in each block")
        for v in value[name]:
            integer(v, name, maximum=order - 1)
    integer(value["memory"], "memory", maximum=order - 1)
    integer(value["input_bits"], "input_bits", maximum=order)


def _compact(record):
    if type(record) is not dict or "chart_certificate" in record:
        raise ValueError("compact cyclic records must omit chart_certificate")
    return {**record, "chart_certificate": None}


def _orbits(record, n, k):
    envelope(_compact(record))
    if integer(record["n"], "n") != n or integer(record["k"], "k") != k:
        raise ValueError("cyclic orbit dimensions differ from chart")
    interval(record, n, k, distance=False)
    winner = record["winner"]
    if not k:
        if winner is not None or record["orbits"] or record["covered_labels"] or not record["coverage_complete"]:
            raise ValueError("zero-dimensional chart cannot have nonempty orbit evidence")
        return
    require_fields(winner, ("coordinates", "boundary_multiplier", "weight"))
    _coordinates(winner["coordinates"], k)
    word(winner["boundary_multiplier"], (n - k) // 2)
    if integer(winner["weight"], "weight") != record["upper_bound"]:
        raise ValueError("cyclic winner weight differs from upper bound")
    for row in record["orbits"]:
        require_fields(row, ("coordinates", "period", "coset"))
        _coordinates(row["coordinates"], k)
        if not integer(row["period"], "period", maximum=n // 2):
            raise ValueError("cyclic period must be positive")
        coset = row["coset"]
        validate_envelope(_compact(coset))
        if (coset["sector"] != "z" or coset["source"] != record["source"]
                or coset["coordinates"] != row["coordinates"]):
            raise ValueError("cyclic coset differs from enclosing orbit")
        interval(coset, n, k, distance=False)
        word(coset["boundary_multiplier"], (n - k) // 2)
        _geometry(coset["geometry"], n // 2)


def validate_operation(op, args, params):
    """Refine the nominal result type without constructing a lift or replaying a proof."""
    lift = args[0]
    scalar(lift)
    if op == "lift.import_cyclic_chart":
        require_fields(params, ("certificate",))
        if validate_chart(params["certificate"])["order"] != lift.mx:
            raise ValueError("cyclic chart order differs from lift")
        return lift.id, None
    if op in PHYSICAL_OPS:
        validate_inputs(op, args)
    elif op == "lift.cyclic_transport":
        child, claim = args[1:]
        if (child.op != "lift.cyclic_component" or child.inputs != (lift.id,)
                or claim.code_id != child.id):
            raise ValueError("cyclic transport requires a direct component and its own claim")
    elif any(arg.code_id != lift.id for arg in args[1:]):
        raise ValueError("cyclic evidence is bound to a different lift node")
    if op.startswith("lift.import_cyclic_"):
        require_fields(params, ("record",))
        record = params["record"]
        if type(record) is not dict:
            raise ValueError("expected a compact cyclic record")
        source(record.get("source"))
        k = args[1]._declared_chart_k
        validator = {"lift.import_cyclic_logical": _logical, "lift.import_cyclic_low_weight": _layers,
                     "lift.import_cyclic_distance": _orbits}[op]
        validator(record, lift.n, k)
    else:
        require_fields(params, ())
    return lift.id, "pauli"
