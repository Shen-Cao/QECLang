"""Search for short Z words on order-63 cyclic seed pairs using packed incidences."""
import argparse
import json
from pathlib import Path
import sys

if __package__:
    from . import compact_common as common
else:
    # Isolated Python omits the script directory from the module search path.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import compact_common as common

ring = common.algebra
DEFAULT_MAX_NODES = 1024


class SearchLimitExceeded(RuntimeError):
    """The per-template allowance ended before a witness was found."""


def _limit(max_nodes):
    if type(max_nodes) is not int or not 0 <= max_nodes < 2**63:
        raise ValueError("max_nodes must be a nonnegative bounded integer")
    if not max_nodes:
        raise SearchLimitExceeded("template search has no node allowance")


def _cofactor(divisor):
    """Divide x^63 + 1 by a common syndrome divisor in GF(2)[x]."""
    if type(divisor) is not int or not 1 < divisor <= ring.MODULUS:
        raise ValueError("expected a nonconstant polynomial of degree at most 63")
    value, quotient = ring.MODULUS, 0
    while value.bit_length() >= divisor.bit_length():
        shift = value.bit_length() - divisor.bit_length()
        quotient ^= 1 << shift
        value ^= divisor << shift
    if value or not 0 < quotient.bit_count() <= 8 or not ring._rem(quotient, divisor):
        raise ArithmeticError("invalid common cofactor")
    return quotient


def _incidence(s, t):
    """Column j in each block has syndrome x^j times that block's polynomial."""
    columns, rows, by_syndrome = [], [0] * ring.L, {}
    for seed in (s, t):
        for i in range(ring.L):
            column = ((seed << i) | (seed >> (ring.L - i))) & ring.MASK
            bit = 1 << len(columns)
            columns.append(column)
            by_syndrome[column] = by_syndrome.get(column, 0) | bit
            for r in ring._sites(column):
                rows[r] |= bit
    return columns, rows, by_syndrome


def _choices(rows, syndrome, forbidden, remaining):
    """Branch on one violated check, packing disjoint neighborhoods for a lower bound."""
    best, width, occupied, packed = 0, 0, 0, 0
    for row in ring._sites(syndrome):
        available = rows[row] & ~forbidden
        count = available.bit_count()
        if not count:
            return 0
        if not best or count < width:
            width, best = count, available
        if not (available & occupied):
            packed += 1
            if packed > remaining:
                return 0
            occupied |= available
    # At equality every additional site has to hit a packed check.
    return best & occupied if packed == remaining else best


def find_word(s, t, *, max_nodes=DEFAULT_MAX_NODES):
    """Return (p, q, visited) for a closed word with a component outside (g).

    Since each column is odd, every closed support has even size. A minimum
    qualifying word cannot contain a nonempty closed subset inside (g)².
    Removing such a subset preserves closure and the nonzero remainder.
    """
    if any(type(x) is not int or not 0 < x <= ring.MASK or x.bit_count() != 5 for x in (s, t)):
        raise ValueError("expected two order-63 masks of weight five")
    _limit(max_nodes)
    divisor = ring._gcd(ring._gcd(ring.MODULUS, s), t)
    if divisor == 1:
        raise ValueError("there are no logical qubits")
    columns, rows, by_syndrome = _incidence(s, t)
    nodes = 0

    def visit(word, forbidden, syndrome, remaining):
        nonlocal nodes
        if nodes == max_nodes:
            raise SearchLimitExceeded(f"template reached the limit of {max_nodes} nodes")
        nodes += 1
        if not syndrome:
            p, q = word & ring.MASK, word >> ring.L
            if ring._rem(p, divisor) or ring._rem(q, divisor):
                return p, q, nodes
            return None
        if remaining == 1:
            choices = by_syndrome.get(syndrome, 0) & ~forbidden
        else:
            choices = _choices(rows, syndrome, forbidden, remaining)
        # Earlier alternatives are forbidden in each later sibling so every
        # completion belongs to the first available site it contains.
        children = []
        for site in ring._sites(choices):
            updated = syndrome ^ columns[site]
            violations = updated.bit_count()
            if violations <= 5 * (remaining - 1):
                children.append((violations, site, updated))
        for _, site, updated in sorted(children):
            bit = 1 << site
            forbidden |= bit
            found = visit(word | bit, forbidden, updated, remaining - 1)
            if found is not None:
                return found
        return None

    # Translate one left site to zero, or use the right root for a right-only word.
    for through in (6, 8):
        for root, earlier in ((0, 0), (ring.L, ring.MASK)):
            bit = 1 << root
            found = visit(bit, earlier | bit, columns[root], through - 1)
            if found is not None:
                return found
    raise ValueError("no closed word through weight eight with a nonzero component modulo the gcd")


def generate(*, max_nodes=DEFAULT_MAX_NODES, stats=None):
    """Search the least remaining pair of each orbit in the reconstructed catalogue.

    One node is a visited nonempty support, including roots and leaves.
    Both blocks and both depth limits share the same per-template allowance.
    The catalogue census, fixed 126-column setup and orbit maps are separate.
    """
    _limit(max_nodes)
    masks = sorted(_cofactor(g) for g in (0x4081, 0x41049))
    pending, signatures = common.residues(masks)
    size, operators, visits = len(pending), [], []
    for key in sorted(pending):
        if key not in pending:
            continue
        s, t = key & ring.MASK, key >> ring.L
        try:
            p, q, nodes = find_word(s, t, max_nodes=max_nodes)
        except SearchLimitExceeded as exc:
            raise SearchLimitExceeded(f"pair {hex(key)}: {exc}") from exc
        g = ring._gcd(signatures[s], signatures[t])
        if (not 0 < p.bit_count() + q.bit_count() <= 8 or ring._product(s, p) != ring._product(t, q)
                or not (ring._rem(p, g) or ring._rem(q, g))):
            raise ArithmeticError("candidate failed closure, weight or nonmembership")
        orbit = {image for image, _ in common.images(s, t)}
        if key not in orbit or not orbit <= pending:
            raise ArithmeticError("incomplete residual orbit")
        pending.difference_update(orbit)
        operators.append(list(ring._sites(p | (q << ring.L))))
        visits.append(nodes)
    if pending:
        raise ArithmeticError("uncovered residual pairs")
    if stats is not None:
        stats.update(pairs=size, templates=len(operators), nodes=sum(visits),
                     peak_nodes=max(visits, default=0), visits=visits)
    return dict(schema=common.SCHEMA, common=list(map(hex, masks)), operators=operators)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-nodes", type=int, default=DEFAULT_MAX_NODES,
                        help="maximum visited supports per template (default %(default)s)")
    args = parser.parse_args(argv)
    try:
        table = generate(max_nodes=args.max_nodes)
    except (ValueError, SearchLimitExceeded, ArithmeticError) as exc:
        status = "budget_exhausted" if isinstance(exc, SearchLimitExceeded) else "failed"
        print(json.dumps(dict(status=status, reason=str(exc)), sort_keys=True), file=sys.stderr)
        return 2
    print(json.dumps(table, sort_keys=True, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
