"""Isolated integer replay of three binary minimum and pair-obstruction proofs."""
import argparse
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
from random import Random


CASES = {108: "x", 1379: "x", 1544: "z"}
SEED = 4021031
L, N = 63, 126
A, B = (0, 33, 35, 57, 62), (0, 3, 15, 23, 50)


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _unique(pairs):
    data = dict(pairs)
    _require(len(data) == len(pairs), "duplicate key")
    return data


def _read(path):
    with path.open("rb") as stream:
        raw = stream.read(65537)
    _require(len(raw) <= 65536, "proof exceeds 64 KiB")
    return json.loads(raw.decode("ascii"), object_pairs_hook=_unique)


def _fields(data, *keys):
    _require(type(data) is dict and data.keys() == set(keys), "unexpected proof fields")


def _weights(vector, length):
    _require(type(vector) is list and len(vector) == length and
             all(type(x) is int and 0 <= x < 2**63 for x in vector), "invalid integer charges")


def _matrix(component):
    left, right = (B, A) if component == "x" else (A, B)
    return [sum(1 << ((r + i) % L) for i in left) |
            sum(1 << (L + (r - j) % L) for j in right) for r in range(L)]


def _identity(rows):
    raw = {"kind": "binary_matrix", "ncols": N, "rows": list(map(hex, rows))}
    return sha256(json.dumps(raw, sort_keys=True, separators=(",", ":")).encode("ascii")).hexdigest()


def _syndrome(rows, word):
    return sum(((word & row).bit_count() % 2) << i for i, row in enumerate(rows))


def _sum_rows(rows, indices):
    _require(type(indices) is list and all(type(i) is int and 0 <= i < L for i in indices)
             and indices == sorted(set(indices)), "invalid row combination")
    mask = 0
    for i in indices:
        mask ^= rows[i]
    return mask


def _obstruction(rows, syndrome, proof):
    _fields(proof, "schema", "source", "correction", "syndrome", "weight", "charges", "capacity")
    _require(proof["schema"] == "qeclang.pair_obstruction.v1" and proof["source"] == _identity(rows)
             and proof["syndrome"] == hex(syndrome), "wrong obstruction identity")
    charges = proof["charges"]
    _weights(charges, N)

    def load(row):
        return sum(x for j, x in enumerate(charges) if (row >> j) & 1)

    loads = [load(r) for i, r in enumerate(rows) if (syndrome >> i) & 1]
    for i, j in combinations(range(L), 2):
        if ((syndrome >> i) ^ (syndrome >> j)) & 1:
            loads.append(load(rows[i] ^ rows[j]))
    floor = min(loads)
    _require(type(proof["capacity"]) is int and 0 < floor == proof["capacity"]
             and sum(charges) <= 7*floor, "site charges fail the obstruction")
    return {"covered_equations": len(loads), "site_total": sum(charges), "minimum_load": floor}


def _minimum(rows, syndrome, extension, candidate):
    _fields(extension, "schema", "source", "syndrome", "combinations", "proof")
    _require(extension["schema"] == "qeclang.redundant_minimum.v1"
             and extension["source"] == _identity(rows) and extension["syndrome"] == hex(syndrome),
             "wrong minimum identity")
    terms = extension["combinations"]
    _require(type(terms) is list and 1 <= len(terms) <= 128, "invalid number of XORs")
    expanded = rows.copy()
    for indices in terms:
        _require(type(indices) is list and len(indices) in (2, 3), "expected pairs or triples")
        mask = _sum_rows(rows, indices)
        _require(mask and mask not in expanded and (mask & candidate).bit_count() % 2,
                 "extraneous or duplicate XOR")
        expanded.append(mask)
    triples = sum(len(term) == 3 for term in terms)
    _require(terms == sorted(terms) and triples, "missing or unordered triple checks")
    proof = extension["proof"]
    _fields(proof, "schema", "source", "syndrome", "correction", "weight", "prices",
            "capacity", "parity_rows")
    label = _syndrome(expanded, candidate)
    _require(proof["schema"] == "qeclang.minimum_correction.v1" and proof["source"] == _identity(expanded)
             and proof["syndrome"] == hex(label) and proof["correction"] == hex(candidate)
             and type(proof["weight"]) is int and proof["weight"] == 9, "wrong expanded problem")
    prices = proof["prices"]
    _weights(prices, len(expanded))
    _require(all(prices[L:]) and all(not p or (label >> i) & 1 for i, p in enumerate(prices)),
             "incorrectly supported row prices")
    capacity = max(sum(p for r, p in zip(expanded, prices, strict=True) if (r >> j) & 1)
                   for j in range(N))
    _require(type(proof["capacity"]) is int and 0 < capacity == proof["capacity"], "wrong column load")
    use_parity = proof["parity_rows"] is not None
    if use_parity:
        _require(_sum_rows(rows, proof["parity_rows"]) == (1 << N)-1, "incorrect parity witness")
    _require(sum(prices) > (7 if use_parity else 8)*capacity, "no strict price gap")
    return {"pairs": len(terms)-triples, "triples": triples, "row_total": sum(prices),
            "maximum_load": capacity}


def verify(directory):
    rng = Random(SEED)
    cases = []
    for index in range(max(CASES)+1):
        labels = [rng.randrange(1, 4) if rng.random() < .05 else 0 for _ in range(N)]
        if index not in CASES:
            continue
        sector = CASES[index]
        component = 1 if sector == "x" else 2
        error = sum(1 << i for i, bits in enumerate(labels) if bits & component)
        rows = _matrix(sector)
        syndrome = _syndrome(rows, error)
        obstacle = _read(directory/f"{index}-obstruction.json")
        extension = _read(directory/f"{index}-minimum.json")
        negative = _obstruction(rows, syndrome, obstacle)
        candidate = int(obstacle["correction"], 16)
        _require(0 < candidate.bit_length() <= N and candidate.bit_count() == 9
                 and type(obstacle["weight"]) is int and obstacle["weight"] == 9
                 and obstacle["correction"] == hex(candidate) and _syndrome(rows, candidate) == syndrome,
                 "wrong candidate syndrome or weight")
        positive = _minimum(rows, syndrome, extension, candidate)
        cases.append(dict(index=index, component=sector, syndrome=hex(syndrome), correction=hex(candidate),
                          minimum_weight=9, **negative, **positive))
    return {"status": "verified", "cases": cases}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    try:
        result = verify(parser.parse_args(argv).directory)
    except (ValueError, TypeError, KeyError, OSError, RecursionError, ArithmeticError) as exc:
        print(json.dumps({"status": "invalid", "reason": str(exc)[:512]}))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
