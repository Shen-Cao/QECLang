"""Independent ordered checks, rank, logical pairs and bounded finite replay."""

from qeclang.algebra import SparseBinaryMatrix
from qeclang.analysis.frame_io import import_logical_frame
from qeclang.codes import SparseCSSCode
from qeclang.workflow.json_input import canonical_json, loads_json

from .check_126 import literal_checks, verify_sector
from .e2_record import (
    FRAME_LIMITS,
    N,
    ORDER,
    RECORD_LIMITS,
    SCHEMA,
    SECTORS,
    coordinates,
    digest,
    obligation,
    profile,
    source,
)

MAX_HALVES = 1_287_002  # Two sectors through half-weight four.


class ReplayLimit(ValueError):
    """No interval is issued on an incomplete replay."""


def _fields(value, fields, name):
    if type(value) is not dict or set(value) != set(fields):
        raise ValueError(f"invalid {name} fields")


def _equal(value, expected, name):
    # JSON distinguishes integer positions from booleans and integral floats.
    if canonical_json(value) != canonical_json(expected):
        raise ValueError(f"{name} mismatch")


def _admit(manifest, wire):
    data, key, case = source(manifest)
    if type(wire) is not bytes:
        raise TypeError("expected record bytes")
    record = loads_json(wire, limits=RECORD_LIMITS)
    if canonical_json(record).encode("ascii") != wire:
        raise ValueError("noncanonical record bytes")
    _fields(record, ("schema", "body", "sha256"), "envelope")
    _equal(record["schema"], SCHEMA, "schema")
    body = record["body"]
    _equal(record["sha256"], digest(dict(schema=SCHEMA, body=body)), "record digest")
    _fields(
        body,
        (
            "manifest",
            "source",
            "reference",
            "coordinates",
            "n",
            "k",
            "ranks",
            "checks",
            "rref",
            "profiles",
            "frame",
            "selected",
            "exclusion",
        ),
        "body",
    )
    _equal(body["source"], key, "manifest digest")
    _equal(body["manifest"], data, "manifest")
    _equal(body["reference"], case.reference, "reference")
    _equal(body["coordinates"], coordinates(), "physical coordinates")
    _equal(body["n"], N, "physical width")
    if body["exclusion"] is not None:
        _equal(body["exclusion"], obligation(case), "exclusion layers")
    return body, case, record["sha256"]


def _word(row, width=N):
    if (
        type(row) is not list
        or len(row) > width
        or any(type(i) is not int or not 0 <= i < width for i in row)
        or row != sorted(set(row))
    ):
        raise ValueError("invalid ordered physical support")
    return sum(1 << i for i in row)


def _ordered(order, a, b, checks):
    """Compare every physical bit before considering span or distance."""
    _fields(checks, SECTORS, "checks")
    expected = literal_checks(order, a, b)
    for s, rows in zip(SECTORS, expected, strict=True):
        given = checks[s]
        if (
            type(given) is not list
            or len(given) != order
            or tuple(_word(row, 2 * order) for row in given) != rows
        ):
            raise ValueError(f"ordered {s} checks mismatch")
    return expected


def _rank(rows):
    # High-bit pivots, independently of packed low-column RREF production.
    pivots = {}
    for word in rows:
        while word:
            p = word.bit_length()
            if p not in pivots:
                pivots[p] = word
                break
            word ^= pivots[p]
    return len(pivots)


def _commuting(xs, zs):
    if any((x & z).bit_count() % 2 for x in xs for z in zs):
        raise ValueError("noncommuting checks")


def _basis(rows, given, rank):
    if type(given) is not list or len(given) != rank:
        raise ValueError("invalid reduced row count")
    basis = tuple(_word(row) for row in given)
    if _rank(basis) != rank or _rank(rows + basis) != rank:
        raise ValueError("different generator span")
    pivots = [word & -word for word in basis]
    mask = sum(pivots)
    if pivots != sorted(set(pivots)) or any(
        word & mask != pivot for word, pivot in zip(basis, pivots, strict=True)
    ):
        raise ValueError("expected ordered RREF")
    return basis


def _presentation(body):
    def offsets(key):
        return [j for (j,) in body["manifest"][key]["entries"][0][0]]

    checks = body["checks"]
    hx, hz = _ordered(ORDER, offsets("a"), offsets("b"), checks)
    _commuting(hx, hz)
    ranks = {"x": _rank(hx), "z": _rank(hz)}
    k = N - sum(ranks.values())
    _equal(body["ranks"], ranks, "sector ranks")
    _equal(body["k"], k, "logical dimension")
    reduced = body["rref"]
    _fields(reduced, SECTORS, "rref")
    _commuting(_basis(hx, reduced["x"], ranks["x"]), _basis(hz, reduced["z"], ranks["z"]))
    profiles = {}
    for s in SECTORS:
        original = profile(checks[s])
        if original["row_weights"] != [(10, ORDER)] or original["column_degrees"] != [(5, N)]:
            raise ValueError("unexpected physical incidence")
        profiles[s] = dict(original=original, rref=profile(reduced[s]))
    _equal(body["profiles"], profiles, "locality")

    sparse = SparseCSSCode(
        *(SparseBinaryMatrix.from_supports(checks[s], N) for s in SECTORS),
        max_validation_work=FRAME_LIMITS["max_work"],
    )
    frame = body["frame"]
    imported = import_logical_frame(sparse, frame, **FRAME_LIMITS)
    _equal(imported.k, k, "frame dimension")
    for s, logicals in (("x", imported.x_logicals), ("z", imported.z_logicals)):
        _equal(frame[f"{s}_logicals"], logicals.rows, "ordered logical supports")
        for matrix in frame[f"rank_{s}"].values():
            if any(hex(int(row, 16)) != row for row in matrix["rows"]):
                raise ValueError("noncanonical rank word")
    return hx, hz, ranks, k, profiles


def _pair(pair, same, opposite):
    _fields(pair, ("sites", "dual", "weight"), "logical pair")
    word, dual = _word(pair["sites"]), _word(pair["dual"])
    _equal(pair["weight"], word.bit_count(), "physical weight")
    _commuting((word,), opposite)
    _commuting((dual,), same)
    if not (word & dual).bit_count() % 2:
        raise ValueError("logical pair needs odd overlap")
    # A stabilizer would be orthogonal to the closed partner.
    return word, dual


def _witnesses(selected, case, hx, hz):
    _fields(selected, SECTORS, "selected pairs")
    z, x_dual = _pair(selected["z"], hz, hx)
    x, z_dual = _pair(selected["x"], hx, hz)
    if selected["z"]["sites"] != list(case.z_sites) or x_dual != case.x_partner:
        raise ValueError("different selected Z pair")
    for i in range(N):
        j = (ORDER if i < ORDER else 0) + (-i) % ORDER
        if (z >> i) & 1 != (x >> j) & 1 or (x_dual >> i) & 1 != (z_dual >> j) & 1:
            raise ValueError("different selected X pair")
    return {"x": x.bit_count(), "z": z.bit_count()}


def inspect(manifest, wire, *, max_halves=MAX_HALVES):
    """Return only checked facts. Invalid or unaffordable records raise ValueError."""
    if type(max_halves) is not int or not 0 <= max_halves <= MAX_HALVES:
        raise ValueError("invalid half budget")
    body, case, identifier = _admit(manifest, wire)
    plan = body["exclusion"]
    work = 0 if plan is None else 2 * sum(row["anchored_halves"] for row in plan["layers"])
    if work > max_halves:
        raise ReplayLimit("exclusion exceeds half budget")
    hx, hz, ranks, k, profiles = _presentation(body)
    upper = _witnesses(body["selected"], case, hx, hz)
    coverage = {}
    lower = 1
    if plan is not None:
        for s, same, opposite in (("x", hx, hz), ("z", hz, hx)):
            result = verify_sector(ORDER, same, opposite, case.through)
            _equal(result["rank"], ranks[s], "replay rank")
            _equal(result["excluded_through"], case.through, "replay depth")
            actual = [
                {key: layer[key] for key in ("half_weight", "anchored_halves")}
                for layer in result["layers"]
            ]
            _equal(actual, plan["layers"], "replayed layers")
            coverage[s] = result
        lower = case.through + 1
    # A nontrivial mixed logical has a nontrivial pure component on a subset.
    minimum = min(upper.values())
    if lower > minimum:
        raise ValueError("inconsistent distance evidence")
    return dict(
        status="checked",
        record=identifier,
        source=body["source"],
        n=N,
        k=k,
        ranks=ranks,
        frame_pairs=k,
        selected=body["selected"],
        profiles=profiles,
        coverage=coverage,
        halves=work,
        gap="exclusion not requested" if plan is None else None,
        sectors={s: [lower, upper[s]] for s in SECTORS},
        interval=[lower, minimum],
        distance=minimum if minimum == lower else None,
    )
