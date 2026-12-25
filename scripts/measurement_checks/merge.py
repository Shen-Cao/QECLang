"""Check a code-level Z merge against the ordered two-block CSS input."""

from evidence_runtime import fields, require
from evidence_wire import equal
from port_checks.contract import digest
from port_checks.reader import check
from qeclang.algebra import BinaryMatrix
from qeclang.algebra.binary import set_bits

SOURCE = "9b2d396776c06aea7c8c406406b95b8eca6b7a1cbf987f085cfb4bade02723be"


def _matrix(rows, m, n):
    require(type(rows) is list and len(rows) == m, "merge_shape")
    for row in rows:
        require(type(row) is list and len(row) == n, "merge_shape")
        require(all(type(v) is int and v in (0, 1) for v in row), "merge_bit")
    return BinaryMatrix.from_dense(rows)


def _logical(rows):
    require(type(rows) is list and len(rows) == 1, "merge_logical")
    sites = rows[0]
    require(type(sites) is list and 1 <= len(sites) <= 17, "merge_logical")
    require(all(type(i) is int and 0 <= i < 17 for i in sites), "merge_site")
    require(sorted(set(sites)) == sites, "merge_order")
    return sum(1 << i for i in sites)


def verify(source, stabilizers, axes):
    """M embeds Z chains. X checks and X logicals restrict by the transpose."""
    fields(source, "schema body sha256", "merge")
    require(source["schema"] == "qeclang.ssip.steane.v1", "merge_schema", "unsupported")
    b = source["body"]
    require(source["sha256"] == digest(dict(schema=source["schema"], body=b)), "merge_digest")
    fields(
        b,
        "producer version command imports call PX PZ MergeMap NewQubits NewZStabs "
        "NewXStabs OldXLogicals OldZLogicals NewXLogicals NewZLogicals",
        "merge_fields",
    )
    x = _matrix(b["PX"], 6, 17)
    z = _matrix(b["PZ"], 9, 17)
    m = _matrix(b["MergeMap"], 17, 14)
    check(not any((x @ z.T).rows), "merge_css")
    check((x.rank(), z.rank()) == (6, 9), "merge_rank")

    # The first six rows place the two specified supports, then three new
    # sites, then the remaining old sites in their original order.
    selected = [1, 4, 6, 8, 11, 13]
    others = [q for q in range(14) if q not in selected]
    check(
        m.rows == tuple(1 << q for q in selected) + (0,) * 3 + tuple(1 << q for q in others),
        "merge_map",
    )
    fresh = [i for i, row in enumerate(m.rows) if not row]
    equal(b["NewQubits"], fresh, "new_sites", "invalid_candidate")
    hx = BinaryMatrix(tuple(p.x for p in stabilizers if p.x), 14)
    hz = BinaryMatrix(tuple(p.z for p in stabilizers if p.z), 14)
    # Each X check restricts to the corresponding old row. Each old Z row
    # embeds exactly, so removing these identifies the new checks.
    check(x @ m == hx, "merge_x_rows")
    check(z.rows[3:] == (hz @ m.T).rows, "merge_z_rows")
    equal(b["NewXStabs"], [], "new_x", "invalid_candidate")
    equal(b["NewZStabs"], [0, 1, 2], "new_z", "invalid_candidate")
    product = z.T.matvec(0b111)
    preimage = m.T.matvec(product)
    check(product == 63 and m.matvec(preimage) == product, "merge_product")
    xa, xb, za, zb = axes
    for shift, rep in ((0, za), (7, zb)):
        part = preimage & (127 << shift)
        check(part ^ rep.z == (hz.rows[0] ^ hz.rows[1]) << shift, "merge_frame")
    check(hz.contains(preimage ^ za.z ^ zb.z), "merge_frame")

    ox, nx, oz, nz = (_logical(b[name + "Logicals"]) for name in ("OldX", "NewX", "OldZ", "NewZ"))
    check(
        not any(z.matvec(v) for v in (ox, nx)) and not any(x.matvec(v) for v in (oz, nz)),
        "merge_centralizer",
    )
    pairing = BinaryMatrix((ox, nx), 17) @ BinaryMatrix((oz, nz), 17).T
    check(pairing == BinaryMatrix.identity(2), "merge_pairing")

    # Old Z classes coincide in the merge. The new Z is outside the
    # embedded input plus Z checks, and the new X pulls back trivially.
    check(all(z.contains(oz ^ m.matvec(v.z)) for v in (za, zb)), "merge_old_z")
    check(not BinaryMatrix(m.T.rows + z.rows, 17).contains(nz), "merge_new_z")
    old_x, new_x = m.T.matvec(ox), m.T.matvec(nx)
    check(hx.contains(old_x ^ xa.x ^ xb.x) and hx.contains(new_x), "merge_pullback")
    # Also bind exact source bytes, including the ordered representatives,
    # row bases and producer declaration, even for equivalent replacements.
    require(digest(source) == SOURCE, "merge_source")
    return dict(
        source=SOURCE,
        rank_x=x.rank(),
        rank_z=z.rank(),
        k=17 - x.rank() - z.rank(),
        map_rank=m.rank(),
        new_sites=fresh,
        joint_merged=list(set_bits(product)),
        joint_input=list(set_bits(preimage)),
        frame_joint=list(set_bits(za.z ^ zb.z)),
        difference_z_rows=list(set_bits(hz.T.solve(preimage ^ za.z ^ zb.z))),
        pairing=pairing.to_dense(),
        old_x_pullback=list(set_bits(old_x)),
        new_x_pullback=list(set_bits(new_x)),
        old_z_class="ZA=ZB",
        new_z_outside_input=True,
    )
