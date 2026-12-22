"""Small reference backend. Enumerate stabilizer spans and search by supports."""

from functools import reduce
from itertools import combinations
from math import comb
from operator import xor
from platform import python_version
from time import monotonic

from .protocol import ASSUMPTIONS, RECORD, digest, preflight, sectors


def _span(rows):
    span = {0}
    for row in rows:
        if row not in span:
            span.update([word ^ row for word in span])
    return span


def _orthogonal(word, rows):
    return all((word & row).bit_count() % 2 == 0 for row in rows)


def _image(rows, supports):
    return [reduce(xor, (rows[i] for i in indices), 0) for indices in supports]


def _presentation(q):
    css = q["input"]
    target = {"n": css["n"]}
    if "permutation" in q:
        for sector, order in q["permutation"].items():
            key = "h" + sector
            target[key] = [css[key][i] for i in order]
        return dict(target=target, permutation=q["permutation"]), True

    maps = q["row_maps"]
    equivalent = True
    for sector in ("x", "z"):
        key = "h" + sector
        target[key] = _image(css[key], maps[sector + "_forward"])
        if _image(target[key], maps[sector + "_reverse"]) != css[key]:
            equivalent = False
    return dict(target=target, row_maps=maps), equivalent


def _search(css, sector, span, through, tick):
    n = css["n"]
    same, opposite = (css["hx"], css["hz"]) if sector == "x" else (css["hz"], css["hx"])

    def logical(word):
        return word not in span and _orthogonal(word, opposite)

    layers = []
    witness = None
    for weight in range(1, through + 1):
        for support in combinations(range(n), weight):
            tick()
            word = sum(1 << i for i in support)
            if logical(word):
                witness = word
                break
        if witness is not None:
            break
        layers.append(comb(n, weight))
    # A fixed-size scan for any representative and dual, separate from layer coverage.
    if witness is None:
        for word in range(1, 1 << n):
            tick()
            if logical(word):
                witness = word
                break
    for dual in range(1, 1 << n):
        tick()
        if _orthogonal(dual, same) and (dual & witness).bit_count() % 2:
            return dict(word=witness, dual=dual, weight=witness.bit_count(), layers=layers)
    raise ArithmeticError("missing paired representative")


def _interval(lower, upper):
    return dict(lower=lower, upper=upper, exact=upper if upper == lower else None)


def produce(request):
    """Produce untrusted evidence. Invalid requests raise before execution."""
    q = preflight(request)
    css = q["input"]
    limits = q["limits"]
    deadline = monotonic() + limits["milliseconds"] / 1000

    def tick():
        if monotonic() >= deadline:
            raise TimeoutError

    origin = digest(q)
    artifact, equivalent = _presentation(q)
    artifact.update(origin=origin, proofs={})
    claims = {}
    status = "completed"
    try:
        tick()
        if not equivalent or any(not _orthogonal(x, css["hz"]) for x in css["hx"]):
            status = "invalid_input"
        else:
            spans = {s: _span(css["h" + s]) for s in ("x", "z")}
            ranks = {s: len(span).bit_length() - 1 for s, span in spans.items()}
            k = css["n"] - sum(ranks.values())
            claims.update(rank=ranks, k=k)
            if k:
                for s in sectors(q):
                    proof = _search(css, s, spans[s], limits["through"], tick)
                    proof.update(origin=origin, sector=s)
                    artifact["proofs"][s] = proof
                    claims[s] = _interval(len(proof["layers"]) + 1, proof["weight"])
                if q["sector"] == "both":
                    lower = min(claims["x"]["lower"], claims["z"]["lower"])
                    upper = min(claims["x"]["upper"], claims["z"]["upper"])
                    claims["full"] = _interval(lower, upper)
            tick()
    except TimeoutError:
        status = "timeout"
    return dict(
        schema=RECORD,
        request=origin,
        status=status,
        producer=dict(
            name="qeclang.reference",
            version="1",
            environment=python_version(),
            method="span/support",
            cutoff=limits["through"],
            cache=False,
        ),
        assumptions=list(ASSUMPTIONS),
        artifact=artifact,
        edge=[q["expected"], digest(artifact)],
        reported=claims,
        assurance="producer_computed",
    )
