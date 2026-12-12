"""Extract short logical witnesses for the order-63 independent verification.

Only the common words, seed supports and candidate operators matter. No
search, dimension, distance or coverage assertion from the input is trusted.
"""
import argparse
import json
from pathlib import Path
import sys

if __package__:
    from . import compact_common as common
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import compact_common as common


audit = common.algebra
L = audit.L


def _expand(word, stride):
    """Lift one anchored connected component to its original check coordinates."""
    return sum(1 << (stride*j) for j in audit._sites(word))


def _witness(s, t, assessment):
    if s == t:
        return 1, 1
    if audit._product(s, s) == t:
        return s, 1
    nodes = assessment["receipt"]["program"]["nodes"]
    if type(nodes) is not list or len(nodes) > 128:
        raise ValueError("invalid witness program")
    chart, = (n["params"]["certificate"] for n in nodes if n["op"] == "lift.import_cyclic_chart")
    m = chart["order"]
    if type(m) is not int or not 1 <= m <= L or L % m:
        raise ValueError("invalid component order")
    stride = L // m
    sector = chart["sectors"]["z"]
    if tuple(_expand(audit._mask(sector[k], m), stride) for k in ("s", "t")) != (s, t):
        raise ValueError("chart does not reconstruct the anchored seed pair")
    for node in nodes:
        if node["op"] == "css.import_witness":
            certificate = node["params"]["certificate"]["certificate"]
            if certificate["sector"] == "z":
                word = audit._mask(certificate["operator"], 2*m)
                return _expand(word & ((1 << m)-1), stride), _expand(word >> m, stride)
    # A baseline quotient word with coordinates (0,1) needs no translated certificate.
    return _expand(audit._mask(sector["t_prime"], m), stride), _expand(audit._mask(sector["s_prime"], m), stride)


def _check(key, word):
    s, t = key & audit.MASK, key >> L
    p, q = word & audit.MASK, word >> L
    if not 0 < word.bit_count() <= 8 or word.bit_length() > 2*L:
        raise ValueError("logical exceeds weight or physical width limit")
    if audit._product(s, p) != audit._product(t, q):
        raise ValueError("logical has a nonzero syndrome")
    g = audit._gcd(audit._gcd(audit.MODULUS, s), t)
    if not (audit._rem(p, g) or audit._rem(q, g)):
        raise ValueError("nonmembership in the stabilizer span was not established")


def _records(pending, evidence):
    records = {}
    for s, t, assessment in audit._anchors(evidence):
        if (s | (t << L)) not in pending:
            continue
        p, q = _witness(s, t, assessment)
        _check(s | (t << L), p | (q << L))
        orbit = list(common.images(s, t, p, q))
        keys = {key for key, _ in orbit}
        if not pending.issuperset(keys):
            raise ValueError("incomplete residual orbit")
        # Break ties between equal seed keys by the physical operator mask.
        least, word = min(orbit)
        _check(least, word)
        records[least] = word
        pending.difference_update(keys)
    if pending:
        raise ValueError(f"{len(pending)} residual pairs have no supplied logical")
    return [records[key] for key in sorted(records)]


def extract(data):
    """Return a site list for each remaining orbit in increasing minimum-key order."""
    groups = data["screen"]["groups"]
    if type(groups) is not list or len(groups) > audit.MAX_FILES:
        raise ValueError("invalid common word list")
    candidates = {audit._mask(row["bound"]["word"], L) for row in groups if row["bound"] is not None}
    masks = sorted(word for word in candidates if word.bit_count() <= 8)
    pending, _ = common.residues(masks)
    words = _records(pending, data["evidence"])
    return {"schema": common.SCHEMA, "common": [hex(w) for w in masks],
            "operators": [list(audit._sites(word)) for word in words]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="self-contained optimum.json from the order-63 campaign")
    args = parser.parse_args(argv)
    try:
        with args.input.open("rb") as stream:
            raw = stream.read(audit.MAX_BYTES + 1)
        if len(raw) > audit.MAX_BYTES:
            raise ValueError("input byte limit exceeded")
        result = extract(json.loads(raw.decode("utf-8"), object_pairs_hook=audit._object))
    except (ValueError, KeyError, IndexError, TypeError, OSError, RecursionError) as error:
        parser.error(str(error))
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
