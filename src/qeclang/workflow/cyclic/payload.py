"""Shape checks for chart and full-distance artifacts after bounded JSON admission.

The source digest, polynomial identities, physical weights and distance
premises require independent verification against the original construction.
"""
import re

from qeclang.analysis.cyclic_quotient.model import SCHEMA as CHART_SCHEMA, SECTOR_FIELDS
from ..json_input import integer
from ..signatures import require_fields

CLAIM_SCHEMA = "qeclang.cyclic_distance_claim.v1"
DIMENSIONS = ("n", "k", "rank_x", "rank_z")
_WORD = re.compile(r"0x(?:0|[1-9a-f][0-9a-f]*)")
_SOURCE = re.compile(r"[0-9a-f]{64}")


def source(value):
    if type(value) is not str or _SOURCE.fullmatch(value) is None:
        raise ValueError("cyclic source must be a lowercase SHA-256 digest")


def word(value, width):
    """Admit a canonical word by its leading digit without unpacking its coefficients."""
    if (type(value) is not str or not _WORD.fullmatch(value)
            or 4 * (len(value) - 3) + int(value[2], 16).bit_length() > width):
        raise ValueError("cyclic polynomial must be canonical lowercase hex within its width")


def dimensions(value):
    n, k, rx, rz = (integer(value[key], key) for key in DIMENSIONS)
    if n == 0 or n % 2 or rx != rz or n != k + rx + rz:
        raise ValueError("inconsistent scalar cyclic dimensions and ranks")


def interval(value, n, k, *, distance):
    """Check status and endpoint syntax. Orbit records omit the distance field."""
    lo, hi = value["lower_bound"], value["upper_bound"]
    if not k:
        if value["status"] != "no_logicals" or lo is not None or hi is not None:
            raise ValueError("zero-dimensional cyclic codes require empty bounds")
    else:
        if not 1 <= integer(lo, "lower_bound") <= integer(hi, "upper_bound") <= n:
            raise ValueError("invalid cyclic distance endpoints")
        if value["status"] != ("exact" if lo == hi else "bounded"):
            raise ValueError("cyclic status disagrees with finite bounds")
    if distance:
        if k and lo == hi:
            if integer(value["distance"], "distance") != lo:
                raise ValueError("exact cyclic distance differs from endpoints")
        elif value["distance"] is not None:
            raise ValueError("only an exact cyclic interval has a distance")
    if "reason" in value:
        reason = value["reason"]
        if value["status"] == "bounded":
            if type(reason) is not str or not reason:
                raise ValueError("bounded cyclic intervals require a reason")
        elif reason is not None:
            raise ValueError("completed cyclic claims cannot have a stop reason")


def validate_chart(value):
    require_fields(value, ("schema", "source", "order", "claim", "sectors"))
    source(value["source"])
    require_fields(value["claim"], DIMENSIONS)
    dimensions(value["claim"])
    order = integer(value["order"], "order")
    if value["schema"] != CHART_SCHEMA or 2 * order != value["claim"]["n"]:
        raise ValueError("invalid cyclic chart schema or order")
    require_fields(value["sectors"], ("x", "z"))
    for entry in value["sectors"].values():
        require_fields(entry, SECTOR_FIELDS)
        for name, text in entry.items():
            word(text, order + int(name in ("g", "F")))
    return value


def validate_claim(value):
    require_fields(value, ("schema", "source", *DIMENSIONS, "status",
                           "lower_bound", "upper_bound", "distance"))
    if value["schema"] != CLAIM_SCHEMA:
        raise ValueError("unsupported cyclic distance claim schema")
    source(value["source"])
    dimensions(value)
    interval(value, value["n"], value["k"], distance=True)
    return value
