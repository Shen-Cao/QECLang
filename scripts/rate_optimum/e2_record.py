"""Data and producer for two fixed order-63 presentations."""

from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from math import comb

from qeclang.workflow.json_input import JSONLimits, canonical_json, loads_json

SCHEMA = "qeclang.order63.e2.v1"
ORDER = 63
N = 2 * ORDER
SECTORS = ("x", "z")
SOURCE_LIMITS = JSONLimits(max_bytes=4096, max_payload_items=256, max_payload_depth=10)
RECORD_LIMITS = JSONLimits(
    max_bytes=131072,
    max_payload_items=24000,
    max_payload_depth=16,
    max_string_length=256,
    max_integer_bits=32,
)
FRAME_LIMITS = dict(max_axis=N, max_bits=50000, max_work=1000000, max_nonzeros=8000)


@dataclass(frozen=True)
class Case:
    reference: str
    z_sites: tuple[int, ...]
    x_partner: int
    through: int


# Pins identify the *ordered* v1 manifests, independently of filenames.
CASES = {
    "b41047a0e4d8a23fdaf6cb92fbbdf23021af70269f4238c7f6622c852dae0786": Case(
        "docs/experiments/order_63/optimum.md",
        (0, 5, 11, 32, 33, 34, 88, 93, 101, 108),
        0x18B6518557419,
        9,
    ),
    "388900beb588f4a3566e4dc1519ffb8f03ea2076a186353a7dddffa8aab9e310": Case(
        "docs/constructions/cyclic/distance/portfolio_validation.md",
        (2, 3, 16, 18, 24, 30, 51, 94),
        0x27BF2E964FA63,
        7,
    ),
}


def digest(data):
    return sha256(canonical_json(data).encode("ascii")).hexdigest()


def source(manifest):
    if type(manifest) is not bytes:
        raise TypeError("expected manifest bytes")
    data = loads_json(manifest, limits=SOURCE_LIMITS)
    key = digest(data)
    if key not in CASES:
        raise ValueError("unsupported ordered manifest")
    return data, key, CASES[key]


def coordinates():
    return {
        "columns": [[block, j] for block in ("VV", "CC") for j in range(ORDER)],
        "rows": {s: [[s, r] for r in range(ORDER)] for s in SECTORS},
    }


def profile(rows):
    weights = Counter(map(len, rows))
    counts = Counter(j for row in rows for j in row)
    degrees = Counter(counts[j] for j in range(N))
    return dict(
        rows=len(rows),
        incidences=sum(counts.values()),
        row_weights=sorted(weights.items()),
        max_weight=max(weights),
        column_degrees=sorted(degrees.items()),
        max_degree=max(degrees),
    )


def obligation(case):
    """Specify the required work, without asserting that it has been performed."""
    return {
        "method": "rate_optimum.check_126.verify_sector",
        "sectors": list(SECTORS),
        "odd_weights": "odd syndrome columns",
        "through": case.through,
        "layers": [
            dict(half_weight=r, anchored_halves=comb(N, r) - comb(N - 2, r))
            for r in range(1, case.through // 2 + 1)
        ],
    }


def _selected(case):
    from qeclang.algebra.binary import set_bits

    def pair(sites, dual):
        return dict(sites=sorted(sites), dual=sorted(dual), weight=len(sites))

    def exchange(sites):
        return [(1 - j // ORDER) * ORDER + (-j) % ORDER for j in sites]

    dual = list(set_bits(case.x_partner))
    return {
        "z": pair(case.z_sites, dual),
        "x": pair(exchange(case.z_sites), exchange(dual)),
    }


def produce(manifest, *, witness_only=False):
    """Lower a pinned construction and return canonical bytes. No distance search."""
    from qeclang.algebra.binary import set_bits
    from qeclang.analysis.frame_io import export_logical_frame
    from qeclang.constructions.records import ConstructionLimits, from_dict

    data, key, case = source(manifest)
    limits = ConstructionLimits(
        max_factors=1,
        max_order=ORDER,
        max_group_size=ORDER,
        max_rows=1,
        max_columns=1,
        max_entries=2,
        max_terms=10,
        max_sites=N,
    )
    code = from_dict(data, limits=limits).lower(max_bits=19845, max_blocks=4, max_sites=N)
    matrices = {"x": code.hx, "z": code.hz}

    def supports(matrix):
        return [list(set_bits(row)) for row in matrix.rows]

    checks = {s: supports(h) for s, h in matrices.items()}
    reduced = {s: supports(h.row_basis()) for s, h in matrices.items()}
    body = dict(
        manifest=data,
        source=key,
        reference=case.reference,
        coordinates=coordinates(),
        n=code.n,
        k=code.k,
        ranks={s: h.rank() for s, h in matrices.items()},
        checks=checks,
        rref=reduced,
        profiles={s: dict(original=profile(checks[s]), rref=profile(reduced[s])) for s in SECTORS},
        frame=export_logical_frame(code, **FRAME_LIMITS),
        selected=_selected(case),
        exclusion=None if witness_only else obligation(case),
    )
    record = dict(schema=SCHEMA, body=body)
    return canonical_json({**record, "sha256": digest(record)}).encode("ascii")
