"""Verify the unique distance-ten affine orbit at L=63, weight five, k >= 28.

Only common word masks and sparse Z supports are supplied. Recompute the
catalogue, remove the designated orbit and process the remaining pairs in
increasing order of s | (t << 63), skipping every already covered key. Each
submitted support must certify that next pair and all its anchored images.
The designated orbit receives a separate two-sector distance proof.
"""
import argparse
from collections import Counter
import json
from math import gcd
from pathlib import Path
import sys

if __package__:
    from . import compact_common as common
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import compact_common as common


algebra, code = common.algebra, common.code
L = 63
MAX_BYTES = 65_536


def _validate(data):
    if (type(data) is not dict or data.keys() != {"schema", "common", "operators"}
            or data["schema"] != common.SCHEMA):
        raise ValueError("expected the order-63 compact certificate")
    raw, rows = data["common"], data["operators"]
    if type(raw) is not list or not 1 <= len(raw) <= 16:
        raise ValueError("expected one to sixteen common words")
    masks = [algebra._mask(text, L) for text in raw]
    if masks != sorted(set(masks)) or any(w.bit_count() > 8 for w in masks):
        raise ValueError("common masks must increase strictly and have weight at most eight")
    if type(rows) is not list or len(rows) > 512:
        raise ValueError("expected at most 512 physical operators")
    for sites in rows:
        if (type(sites) is not list or not 1 <= len(sites) <= 8
                or any(type(i) is not int or not 0 <= i < 2 * L for i in sites)
                or sites != sorted(set(sites))):
            raise ValueError("expected one to eight strictly increasing physical sites")
    return masks, rows


def _number(text):
    if not text.isdigit() or len(text) > 3:
        raise ValueError("expected a small unsigned integer")
    return int(text)


def parse(payload):
    """Parse a bounded UTF-8 certificate with unique keys and integer sites."""
    if type(payload) is not bytes or len(payload) > MAX_BYTES:
        raise ValueError("expected at most 64 KiB of certificate bytes")
    try:
        data = json.loads(payload.decode("utf-8"), object_pairs_hook=algebra._object,
                          parse_int=_number, parse_float=_number, parse_constant=_number)
    except RecursionError as exc:
        raise ValueError("excessive JSON nesting") from exc
    _validate(data)
    return data


def _gcd(key, signatures):
    s, t = key & algebra.MASK, key >> L
    if s not in signatures or t not in signatures:
        raise ValueError("affine image leaves the anchored catalogue")
    return algebra._gcd(signatures[s], signatures[t])


def _winner(pending, signatures):
    """Check the original row and qubit permutations for every anchored image."""
    orbit = common.winning_images()
    if len(orbit) != 900 or not orbit <= pending:
        raise ValueError("common ceilings omit or contradict the designated orbit")
    hx, hz = code.literal_checks(L, code.A, code.B)
    raw = [[tuple(algebra._sites(row)) for row in checks] for checks in (hx, hz)]
    verified = set()
    for u in range(1, L):
        if gcd(u, L) != 1:
            continue
        for a in code.A:
            for b in code.B:
                left = [u * (i - a) % L for i in code.A]
                right = [u * (i - b) % L for i in code.B]
                s = sum(1 << (-i % L) for i in left)
                t = sum(1 << i for i in right)
                key = s | (t << L)
                if key not in orbit or _gcd(key, signatures).bit_length() != 16:
                    raise ValueError("unexpected designated image or logical dimension")
                # A' = u(A-a), B' = u(B-b). VV sites shift by -ua, CC by
                # +ub. The X row label becomes ur and the Z label u(r-a+b).
                bits = [1 << (u * (i - a) % L) for i in range(L)]
                bits.extend(1 << (L + u * (i + b) % L) for i in range(L))
                if len(set(bits)) != 2 * L:
                    raise ValueError("physical transport is not a site permutation")
                target = code.literal_checks(L, left, right)
                for rows, checks, shift in zip(raw, target, (0, b - a), strict=True):
                    for r, sites in enumerate(rows):
                        if sum(bits[i] for i in sites) != checks[u * (r + shift) % L]:
                            raise ValueError("transport fails an ordered physical check")
                verified.add(key)
    if verified != orbit:
        raise ValueError("incomplete designated orbit verification")
    return verified


def _logical(key, word, signatures):
    """Check closure and a projection outside the boundary ideal (g)."""
    s, t = key & algebra.MASK, key >> L
    p, q = word & algebra.MASK, word >> L
    g = _gcd(key, signatures)
    if not 0 < word.bit_count() <= 8 or word.bit_length() > 2 * L:
        raise ValueError("invalid logical weight or physical width")
    if algebra._product(s, p) != algebra._product(t, q):
        raise ValueError("nonzero syndrome on the supplied member")
    if not (algebra._rem(p, g) or algebra._rem(q, g)):
        raise ValueError("logical nonmembership not established")
    return 2 * (g.bit_length() - 1)


def _consume(pending, signatures, rows):
    sizes = Counter()
    consumed = 0
    for key in sorted(pending):
        if key not in pending:
            continue
        if consumed == len(rows):
            raise ValueError("missing support for a residual orbit")
        word = sum(1 << i for i in rows[consumed])
        consumed += 1
        k = _logical(key, word, signatures)
        reached = set()
        for image, moved in common.images(key & algebra.MASK, key >> L, word & algebra.MASK, word >> L):
            if image in reached:
                continue
            if image not in pending or moved.bit_count() != word.bit_count() or _logical(image, moved, signatures) != k:
                raise ValueError("residual images overlap or change weight or logical dimension")
            reached.add(image)
        if key not in reached or 900 % len(reached):
            raise ValueError("invalid residual orbit size or missing base member")
        pending.difference_update(reached)
        sizes[len(reached)] += 1
    if pending or consumed != len(rows):
        raise ValueError("uncovered pairs or extra physical operators")
    return dict(sorted(sizes.items()))


def _unrestricted(count):
    total, remainder = divmod(count * L * L, 25)
    if remainder:
        raise ValueError("nonintegral anchor incidence count")
    return total


def upper_only(data):
    """Certify d <= 8 off the designated orbit, leaving its distance open."""
    masks, rows = _validate(data)
    classes = algebra._catalog()
    signatures = {s: g for g, supports in classes.items() for s in supports}
    for w in masks:
        if not any(not algebra._product(g, w) and algebra._rem(w, g) for g in classes):
            raise ValueError("unused or invalid common mask")
    population, ceilings, pending = algebra._required(classes, common.expand_common(masks))
    anchored, initial = sum(population.values()), len(pending)
    winning = _winner(pending, signatures)
    pending.difference_update(winning)
    explicit = len(pending)
    sizes = _consume(pending, signatures, rows)
    upper = max([*ceilings.values(), *map(len, rows)], default=0)
    if not 0 < upper <= 8 or sum(size * count for size, count in sizes.items()) != explicit:
        raise ValueError("inconsistent coverage of nonwinning pairs")
    return dict(status="upper_checked", eligible_anchored_pairs=anchored, eligible_pairs=_unrestricted(anchored),
                common_anchored_pairs=anchored - initial, explicit_anchored_pairs=explicit,
                operator_count=len(rows), orbit_sizes={str(k): v for k, v in sizes.items()}, other_max_upper=upper,
                winning_anchored_pairs=len(winning), winning_pairs=_unrestricted(len(winning)),
                unchecked_anchored_pairs=len(pending))


def verify_data(certificate):
    """Prove the maximum and all its attaining presentations, including both sector exclusions."""
    upper = upper_only(certificate)
    witness = code.verify()
    if (witness["status"] != "verified" or witness["order"] != L or witness["k"] != 30
            or witness["d_x"] != 10 or witness["d_z"] != 10 or witness["distance"] != 10
            or witness["orbit"]["anchored"] != upper["winning_anchored_pairs"]
            or witness["orbit"]["unrestricted"] != upper["winning_pairs"]):
        raise ValueError("distance or population of the designated construction was not established")
    return {**upper, "status": "verified", "maximum": 10, "attaining_pairs": upper["winning_pairs"],
            "attaining_anchored_pairs": upper["winning_anchored_pairs"], "winner": witness}


def verify(path):
    with Path(path).open("rb") as stream:
        return verify_data(parse(stream.read(MAX_BYTES + 1)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Verify the order-63 distance optimum and unique affine orbit")
    parser.add_argument("certificate")
    try:
        result = verify(parser.parse_args().certificate)
    except (ValueError, ArithmeticError, OSError) as exc:
        print(json.dumps(dict(status="invalid_certificate", reason=str(exc)), sort_keys=True))
        raise SystemExit(2)
    print(json.dumps(result, sort_keys=True))
