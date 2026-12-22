"""Data-only scalar cyclic lifts. Expansion and checking use different row algorithms."""

from qeclang.constructions.family import CyclicLiftFamily, LaurentMatrix, LiftDomain

from .protocol import admit, canonical_bytes, label, require

SCHEMA = "qeclang.scalar-gb.v1"
ORDERS = (3, 7)


def scalar_gb(order, a, b, *, source):
    """Pin a small scalar lift. Lists contain residues, including repeated terms."""
    return _expression(
        dict(
            schema=SCHEMA,
            source=source,
            order=order,
            a=a,
            b=b,
            domain=list(ORDERS),
            field="GF(2)",
            basis="monomial",
            blocks=["VV", "CC"],
            involution="negate_mod_order",
            action=dict(x=["+a", "-b"], z=["+b", "-a"]),
            layout="block_then_site",
            sign="+",
        )
    )


def _expression(value):
    data = admit(value)
    require(type(data) is dict, "expected scalar lift")
    order = data.get("order")
    require(type(order) is int and order in ORDERS, "outside scalar lift domain")
    label(data.get("source"))
    for name in ("a", "b"):
        terms = data.get(name)
        require(type(terms) is list and len(terms) <= 2 * order, "invalid seed length")
        require(all(type(t) is int and 0 <= t < order for t in terms), "invalid residue")
    return data


def _validated(value):
    data = _expression(value)
    spec = scalar_gb(data["order"], data["a"], data["b"], source=data["source"])
    require(canonical_bytes(data) == canonical_bytes(spec), "unsupported scalar semantics")
    return data


def expand_gb(expression):
    """Specialize the two scalar Laurent entries with the existing lift constructor."""
    expr = _validated(expression)
    order = expr["order"]
    a, b = (LaurentMatrix(((tuple(expr[key]),),), 1) for key in ("a", "b"))
    lift = CyclicLiftFamily(a, b, LiftDomain(order, order)).instantiate(order)
    code = lift.lower(max_sites=14, max_bits=245, max_blocks=4)
    css = dict(n=code.n, hx=list(code.hx.rows), hz=list(code.hz.rows))
    return dict(
        expression=expr,
        specialized={
            key: sorted(t[0] for t in seed.rows[0][0].terms)
            for key, seed in (("a", lift.a), ("b", lift.b))
        },
        columns=[[block, site] for block in expr["blocks"] for site in range(order)],
        rows={
            s: [
                dict(site=i, columns=[j for j in range(code.n) if word >> j & 1])
                for i, word in enumerate(css["h" + s])
            ]
            for s in "xz"
        },
        css=css,
    )


def verify_gb(expression, expansion):
    """Return the ordered CSS only after exact agreement with the host's raw seeds."""
    expr = _validated(expression)
    data = admit(expansion)
    order = expr["order"]
    sites = range(order)
    support = {k: [t for t in sites if expr[k].count(t) % 2] for k in ("a", "b")}
    columns = [["VV" if i < order else "CC", i % order] for i in range(2 * order)]
    rows = {}
    css = {"n": 2 * order}
    for sector, left, right in (("x", "a", "b"), ("z", "b", "a")):
        rows[sector] = []
        css["h" + sector] = []
        for r in sites:
            indices = sorted((r + a) % order for a in support[left])
            indices += sorted(order + (r - b) % order for b in support[right])
            rows[sector].append(dict(site=r, columns=indices))
            css["h" + sector].append(sum(1 << i for i in indices))
    expected = dict(expression=expr, specialized=support, columns=columns, rows=rows, css=css)
    require(canonical_bytes(data) == canonical_bytes(expected), "scalar expansion mismatch")
    require(
        all((x & z).bit_count() % 2 == 0 for x in css["hx"] for z in css["hz"]),
        "noncommuting expansion",
    )
    return css
