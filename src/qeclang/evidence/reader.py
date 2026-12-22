"""Recheck the host's pinned request without invoking the producer or trusting its claims."""

from math import comb

from qeclang.algebra import BinaryMatrix
from qeclang.codes import CSSCode
from qeclang.workflow.row_equivalence import verify_row_equivalence

from .protocol import (
    ASSUMPTIONS,
    FAILURES,
    INSPECTION,
    MAX_WORK,
    PARTIAL,
    RECORD,
    admit,
    digest,
    fields,
    integer,
    label,
    preflight,
    require,
    sectors,
    validate_css,
)


class _Exhausted(Exception):
    pass


def _basis(rows):
    pivots = {}
    for row in rows:
        while row:
            bit = row & -row
            if bit not in pivots:
                pivots[bit] = row
                break
            row ^= pivots[bit]
    return pivots


def _outside(word, basis):
    for bit in sorted(basis):
        if word & bit:
            word ^= basis[bit]
    return bool(word)


def _silent(word, checks):
    return not any((row & word).bit_count() & 1 for row in checks)


def _envelope(q, r):
    fields(
        r,
        (
            "schema",
            "request",
            "status",
            "producer",
            "assumptions",
            "artifact",
            "edge",
            "reported",
            "assurance",
        ),
    )
    require(r["schema"] == RECORD and r["request"] == digest(q), "wrong version or request")
    require(r["status"] in ("completed", *PARTIAL, *FAILURES), "unknown execution status")
    require(r["assumptions"] == ASSUMPTIONS, "wrong assumptions")
    require(
        r["assurance"] in ("producer_computed", "hint", "estimate", "observed"), "invalid assurance"
    )
    meta = r["producer"]
    fields(meta, ("name", "version", "environment", "method", "cutoff", "cache"))
    for key in ("name", "version", "environment", "method"):
        label(meta[key])
    require(
        type(meta["cache"]) is bool and integer(meta["cutoff"], "cutoff") == q["limits"]["through"],
        "invalid execution metadata",
    )
    a = r["artifact"]
    relation = "row_maps" if "row_maps" in q else "permutation"
    fields(a, ("origin", "target", relation, "proofs"))
    require(a["origin"] == r["request"], "artifact belongs to another request")
    require(r["edge"] == [q["expected"], digest(a)], "broken artifact edge")
    target = a["target"]
    require(validate_css(target) == q["input"]["n"], "changed physical dimension")
    for sector in ("x", "z"):
        key = sector if relation == "permutation" else sector + "_forward"
        require(len(target["h" + sector]) == len(q[relation][key]), "changed row count")
    require(digest(a[relation]) == digest(q[relation]), "wrong row map")
    scope = sectors(q)
    require(type(a["proofs"]) is dict and set(a["proofs"]) <= set(scope), "wrong proof scope")
    claims = r["reported"]
    distances = (*scope, "full") if q["sector"] == "both" else scope
    require(type(claims) is dict and set(claims) <= {"rank", "k", *distances}, "unknown claim")
    if "rank" in claims:
        fields(claims["rank"], ("x", "z"))
        for rank in claims["rank"].values():
            integer(rank, "rank")
    if "k" in claims:
        integer(claims["k"], "k")
    for s in distances:
        if s in claims:
            fields(claims[s], ("exact", "lower", "upper"))
            for value in claims[s].values():
                if value is not None:
                    integer(value, "distance")
    for s, p in a["proofs"].items():
        keys = ("origin", "sector", "layers")
        witness = ("word", "dual", "weight") if type(p) is dict and "word" in p else ()
        fields(p, (*keys, *witness))
        require(p["origin"] == a["origin"] and p["sector"] == s, "wrong proof binding")
        for key in witness:
            integer(p[key], key, maximum=(1 << q["input"]["n"]) - 1)
        require(type(p["layers"]) is list and len(p["layers"]) <= meta["cutoff"], "bad layers")
        for count in p["layers"]:
            integer(count, "layer size")
    return a


def _code(css):
    return CSSCode(BinaryMatrix(css["hx"], css["n"]), BinaryMatrix(css["hz"], css["n"]))


def _relation(q, a):
    css = q["input"]
    if "row_maps" in q:
        verify_row_equivalence(_code(css), _code(a["target"]), q["row_maps"])
        return "row_equivalence", q["row_maps"]
    for s in ("x", "z"):
        dest = a["target"]["h" + s]
        src = css["h" + s]
        # preflight proved bijectivity. Invert the target-to-source map.
        inverse = dict(zip(q["permutation"][s], range(len(src))))
        require(all(dest[inverse[i]] == row for i, row in enumerate(src)), "wrong generator image")
    return "row_permutation", q["permutation"]


def _upper(p, same, opposite):
    word, dual, upper = p["word"], p["dual"], p["weight"]
    require(
        _silent(word, opposite.values())
        and _silent(dual, same.values())
        and (word & dual).bit_count() % 2
        and upper == word.bit_count(),
        "invalid logical pair",
    )
    return upper


def _bounds(q, s, p, bases, partial, charge, gaps):
    n = q["input"]["n"]
    other = "z" if s == "x" else "x"
    result = {}
    through = q["limits"]["through"]
    if "word" in p:
        result["upper"] = _upper(p, bases[s], bases[other])
        through = min(through, result["upper"] - 1)
    else:
        gaps.append(f"{s} missing witness")
    if partial:
        return result
    if p["layers"] != [comb(n, i) for i in range(1, through + 1)]:
        gaps.append(f"{s} incomplete exclusion")
        return result
    if through:
        charge((1 << n) - 1)
        for mask in range(1, 1 << n):
            if mask.bit_count() <= through and _silent(mask, bases[other].values()):
                require(not _outside(mask, bases[s]), "logical in excluded layer")
    result["lower"] = through + 1
    if through + 1 == result.get("upper"):
        result["exact"] = through + 1
    return result


def _verify(q, a, partial, charge, gaps):
    css = q["input"]
    charge(1)
    relation, mapping = _relation(q, a)
    require(all(_silent(x, css["hz"]) for x in css["hx"]), "noncommuting checks")
    bases = {s: _basis(css["h" + s]) for s in ("x", "z")}
    ranks = {s: len(b) for s, b in bases.items()}
    k = css["n"] - sum(ranks.values())
    facts = {} if partial else {"rank": ranks, "k": k, relation: mapping}
    if not k:
        require(not a["proofs"], "witness for trivial quotient")
        require(
            q["policy"] != "exact" and not {"upper", "lower"}.intersection(q["required"]),
            "finite distance required for trivial quotient",
        )
        if not partial:
            facts["no_logicals"] = True
        return facts
    bounds = {}
    for s in sectors(q):
        if s in a["proofs"]:
            bounds[s] = _bounds(q, s, a["proofs"][s], bases, partial, charge, gaps)
        else:
            gaps.append(f"{s} missing proof")
            bounds[s] = {}
        for check in ("upper", "lower"):
            require(check not in q["required"] or check in bounds[s], f"missing required {check}")
        require(q["policy"] != "exact" or "exact" in bounds[s], "exact required")
        if bounds[s]:
            facts[s] = bounds[s]
    if q["sector"] == "both":
        full = {}
        uppers = [b["upper"] for b in bounds.values() if "upper" in b]
        if uppers:
            full["upper"] = min(uppers)
        if all("lower" in b for b in bounds.values()):
            full["lower"] = min(b["lower"] for b in bounds.values())
            if full.get("upper") == full["lower"]:
                full["exact"] = full["upper"]
        if full:
            facts["full"] = full
    return facts


def inspect(request, record, *, max_work=MAX_WORK):
    """Return fresh verdicts or an atomic refusal. Never consume a saved inspection."""
    out = dict(
        schema=INSPECTION,
        status="verification_failed",
        predicates=[],
        verified=[],
        trusted=["host request", "JSON admission", "SHA-256", "reader arithmetic"],
        unchecked=["producer identity, environment, cache and reported claims"],
    )
    try:
        remaining = integer(max_work, "reader work", maximum=MAX_WORK)

        def charge(cost):
            nonlocal remaining
            remaining -= cost
            if remaining < 0:
                raise _Exhausted

        q = preflight(request)
        r = admit(record)
        a = _envelope(q, r)
        out.update(request=digest(q), record=digest(r), execution=r["status"])
        if r["status"] in FAILURES:
            out.update(status=r["status"], reason="producer failure")
            return out
        partial = r["status"] in PARTIAL
        gaps = ["interrupted search, no exclusion"] if partial else []
        facts = _verify(q, a, partial, charge, gaps)
        out["unchecked"].extend(gaps)
        if "row_maps" in q:
            out["trusted"].append("bidirectional generator XOR verifier")
        relation = "row equivalence" if "row_maps" in q else "row permutation"
        verified = ["binding", relation, "commutation", "rank"]
        for sector in sectors(q):
            if sector in facts:
                if "upper" in facts[sector]:
                    verified.append(f"{sector} logical, dual, pairing and weight")
                if "lower" in facts[sector]:
                    verified.append(f"{sector} exclusion through {facts[sector]['lower'] - 1}")
        predicates = [
            dict(
                predicate=key,
                value=value,
                assurance=(
                    "relation_checked"
                    if key in ("row_permutation", "row_equivalence")
                    else "independently_checked"
                ),
            )
            for key, value in facts.items()
        ]
        out.update(
            status="partial" if gaps else "checked",
            predicates=predicates,
            verified=verified,
        )
    except _Exhausted:
        out.update(status="budget_exhausted", reason="reader work limit")
    except (TypeError, ValueError) as error:
        out["reason"] = str(error)
    return out
