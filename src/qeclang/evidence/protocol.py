"""Closed data shapes for positive binary CSS evidence, independent of program execution."""

from hashlib import sha256
from math import comb

from qeclang.workflow.json_input import (
    JSONLimitExceeded,
    JSONLimits,
    canonical_json,
    integer,
    loads_json,
    validate_json_data,
)
from qeclang.workflow.row_equivalence import validate_map_supports

LIMITS = JSONLimits(
    max_bytes=65536, max_payload_items=4096, max_payload_depth=12, max_string_length=256
)
MAX_N = 12
MAX_ROWS = 64
MAX_WORK = 100_000
REQUEST = "qeclang.backend.request.v1"
RECORD = "qeclang.backend.record.v1"
INSPECTION = "qeclang.backend.inspection.v1"
ASSUMPTIONS = ["positive_binary_css", "column_i_is_bit_i"]
PARTIAL = ("timeout", "budget_exhausted")
FAILURES = (
    "invalid_input",
    "unsupported",
    "dependency_missing",
    "version_mismatch",
    "backend_error",
    "evidence_unavailable",
    "verification_failed",
)


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def fields(value, keys):
    require(type(value) is dict and value.keys() == set(keys), f"expected fields {keys}")


def label(value):
    require(type(value) is str and value.strip(), "expected nonempty label")


def _snapshot(value):
    """Detach JSON containers under structural limits, then validate the private tree."""
    remaining = LIMITS.max_payload_items
    active = set()

    def capture(item, depth):
        nonlocal remaining
        remaining -= 1
        if remaining < 0:
            raise JSONLimitExceeded("JSON payload exceeds max_payload_items")
        kind = type(item)
        if item is None or kind is str or kind is int or kind is bool or kind is float:
            return item  # Only immutable built-in leaves can be shared.
        require(kind is dict or kind is list, "expected plain JSON data")
        if depth >= LIMITS.max_payload_depth:
            raise JSONLimitExceeded("JSON payload exceeds max_payload_depth")
        require(id(item) not in active, "cyclic Python containers are not JSON data")
        size = len(item)
        if size * (2 if kind is dict else 1) > remaining:
            raise JSONLimitExceeded("JSON payload exceeds max_payload_items")
        active.add(id(item))
        # Charge every visit even if the caller grows a container during capture.
        if kind is list:
            result = [capture(child, depth + 1) for child in item]
        else:
            result = {}
            for key, child in item.items():
                require(
                    type(key) is str and len(key) <= LIMITS.max_string_length,
                    "invalid JSON object key",
                )
                require(key not in result, "duplicate JSON object key")
                result[capture(key, depth + 1)] = capture(child, depth + 1)
        active.remove(id(item))
        require(len(result) == size, "JSON container changed during capture")
        return result

    try:
        private = capture(value, 0)
    except RuntimeError as error:
        # A dictionary iterator can detect a concurrent change of keys.
        raise ValueError("JSON container changed during capture") from error
    return validate_json_data(private, limits=LIMITS)


def canonical_bytes(value):
    return canonical_json(_snapshot(value)).encode("ascii")


def digest(value):
    return sha256(canonical_bytes(value)).hexdigest()


def admit(value):
    if type(value) is str or type(value) is bytes:
        return loads_json(value, limits=LIMITS)
    return _snapshot(value)


def sectors(request):
    sector = request["sector"]
    return ("x", "z") if sector == "both" else (sector,)


def validate_css(css):
    fields(css, ("n", "hx", "hz"))
    n = integer(css["n"], "n", maximum=MAX_N)
    for key in ("hx", "hz"):
        rows = css[key]
        require(type(rows) is list and len(rows) <= MAX_ROWS, "invalid row list")
        for row in rows:
            integer(row, key, maximum=(1 << n) - 1)
    return n


def _check_relation(q):
    if "row_maps" in q:
        maps = q["row_maps"]
        fields(maps, ("x_forward", "x_reverse", "z_forward", "z_reverse"))
        source = (len(q["input"]["hx"]), len(q["input"]["hz"]))
        forward = maps["x_forward"], maps["z_forward"]
        require(
            all(type(rows) is list and len(rows) <= MAX_ROWS for rows in forward),
            "invalid target row count",
        )
        # Reserve space for the target, proofs and record metadata as well as the maps.
        target = (len(forward[0]), len(forward[1]))
        validate_map_supports(maps, source, target, max_indices=2048)
        return
    fields(q["permutation"], ("x", "z"))
    for s in ("x", "z"):
        order = q["permutation"][s]
        count = len(q["input"]["h" + s])
        require(
            type(order) is list
            and len(order) == count
            and all(type(i) is int for i in order)
            and sorted(order) == list(range(count)),
            "invalid row permutation",
        )


def preflight(request):
    """Validate an externally pinned request before allocating spans or search lists."""
    q = admit(request)
    fields(
        q,
        (
            "schema",
            "source",
            "node",
            "input",
            "expected",
            "metric",
            "sector",
            "required",
            "policy",
            "limits",
            "row_maps" if type(q) is dict and "row_maps" in q else "permutation",
        ),
    )
    require(q["schema"] == REQUEST, "unknown request version")
    for name in ("source", "node"):
        label(q[name])
    n = validate_css(q["input"])
    require(q["expected"] == digest(q["input"]), "wrong presentation")
    require(q["metric"] == "hamming" and q["sector"] in ("x", "z", "both"), "unknown scope")
    require(q["policy"] in ("bounds", "exact"), "unknown policy")
    required = q["required"]
    require(
        type(required) is list
        and all(k in ("rank", "relation", "upper", "lower") for k in required)
        and len(set(required)) == len(required),
        "invalid required checks",
    )
    _check_relation(q)
    limits = q["limits"]
    fields(limits, ("through", "candidates", "witness_candidates", "milliseconds"))
    w = integer(limits["through"], "through", maximum=n)
    cap = integer(limits["candidates"], "candidates", maximum=MAX_WORK)
    integer(limits["milliseconds"], "milliseconds", maximum=60000)
    cost = len(sectors(q)) * sum(comb(n, i) for i in range(1, w + 1))
    require(cost <= cap, "candidate budget below requested layers")
    witness_cap = integer(limits["witness_candidates"], "witness_candidates", maximum=MAX_WORK)
    scans = 1 if w == n else 2
    require(len(sectors(q)) * scans * ((1 << n) - 1) <= witness_cap, "insufficient witness budget")
    return q


def make_request(
    css,
    *,
    source,
    node,
    sector="both",
    through=None,
    candidates=MAX_WORK,
    witness_candidates=MAX_WORK,
    milliseconds=60000,
    policy="bounds",
    required=("rank", "relation"),
    permutation=None,
    row_maps=None,
):
    """Host convenience constructor. Pin the return value independently of the backend."""
    css = _snapshot(css)
    n = validate_css(css)
    if type(required) is tuple:
        require(len(required) <= 4, "invalid required checks")
        required = list(required)
    require(permutation is None or row_maps is None, "choose one row relation")
    if permutation is None and row_maps is None:
        permutation = {s: list(range(len(css["h" + s]))) for s in ("x", "z")}
    return preflight(
        dict(
            schema=REQUEST,
            source=source,
            node=node,
            input=css,
            expected=digest(css),
            metric="hamming",
            sector=sector,
            required=required,
            policy=policy,
            **({"permutation": permutation} if row_maps is None else {"row_maps": row_maps}),
            limits=dict(
                through=n if through is None else through,
                candidates=candidates,
                witness_candidates=witness_candidates,
                milliseconds=milliseconds,
            ),
        )
    )
