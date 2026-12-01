"""Strict bounded syntax and binding admission for syndrome-branch records."""
import re

from qeclang.algebra.polynomial import WorkLimitExceeded
from .low_weight_record import _witness
from .branch_support import (BRANCH_SCHEMA, FIELDS, admit_permutations,
                             branch_record_id, request, source_id)


def _keys(value, names):
    if type(value) is not dict or len(value) != len(names) or set(value) != set(names):
        raise ValueError("invalid branch record fields")


def _integer(value):
    if type(value) is not int or value < 0 or value.bit_length() > 4096:
        raise ValueError("branch counters must be portable nonnegative integers")
    return value


def parse_record(code, record, limits, meter, workspace):
    """Admit a source-bound record without checking symmetry or proof identities.

Returned memberships have parsed operator keys and immutable coefficient
tuples. Historical node/work counts are syntax only, never coverage evidence.
    """
    _keys(record, FIELDS)
    if record["schema"] != BRANCH_SCHEMA:
        raise ValueError("unsupported syndrome-branch schema")
    request(record["sector"], record["through"])
    _integer(record["steps"])
    _integer(record["nodes"])
    for key in ("source", "record_id"):
        if type(record[key]) is not str or re.fullmatch(r"[0-9a-f]{64}", record[key]) is None:
            raise ValueError("invalid branch source or record identifier")
    if type(record["permutations"]) is not list:
        raise ValueError("record permutations must be JSON arrays")
    # Count/payload admission precedes traversal of an arbitrarily large array.
    workspace.reserve_permutations(len(record["permutations"]))
    for permutation in record["permutations"]:
        meter.charge()
        if type(permutation) is not list:
            raise ValueError("record permutations must be JSON arrays")
    admit_permutations(code, record["permutations"], limits, meter, workspace)
    status, claim = record["status"], record["claim"]
    memberships, witness = {}, None
    if status == "excluded":
        _keys(claim, ("predicate", "through"))
        if (claim["predicate"] != "nontrivial_weight_exclusion"
                or type(claim["through"]) is not int or claim["through"] != record["through"]
                or record["witness"] is not None or record["reason"] is not None
                or type(record["memberships"]) is not list):
            raise ValueError("invalid branch exclusion claim")
        entries = record["memberships"]
        workspace.reserve(len(entries)*(3*code.n+32))
        same = code.hx if record["sector"] == "x" else code.hz
        previous = 0
        for entry in entries:
            meter.charge()
            _keys(entry, ("operator", "generators"))
            text = entry["operator"]
            if (type(text) is not str or len(text) > max(1, (code.n+3)//4)+2
                    or re.fullmatch(r"0x[1-9a-f][0-9a-f]*", text) is None):
                raise ValueError("branch membership requires a canonical nonzero physical word")
            operator = int(text, 16)
            if (operator <= previous or operator.bit_length() > code.n
                    or operator.bit_count() > min(code.n, record["through"])):
                raise ValueError("membership words must be increasing and within requested support size")
            previous = operator
            indices = entry["generators"]
            if type(indices) is not list or len(indices) > same.nrows:
                raise ValueError("membership generators must be canonical index arrays")
            workspace.add_indices(len(indices))
            workspace.reserve(len(indices)*max(1, same.nrows.bit_length()))
            last = -1
            for index in indices:
                meter.charge()
                if not last < _integer(index) < same.nrows:
                    raise ValueError("membership generators must be distinct, sorted and in range")
                last = index
            meter.charge(len(indices))
            memberships[operator] = tuple(indices)
    elif status == "found":
        _keys(claim, ("predicate", "upper_bound"))
        workspace.reserve(6*code.n)
        witness = _witness(record["witness"], code, record["sector"], record["through"])
        if (claim["predicate"] != "distance_upper_bound"
                or _integer(claim["upper_bound"]) != witness.weight
                or record["witness"]["source"] != record["source"]
                or record["memberships"] is not None or record["reason"] is not None):
            raise ValueError("invalid branch upper claim")
    elif status == "budget_exhausted":
        if (claim is not None or record["memberships"] is not None or record["witness"] is not None
                or type(record["reason"]) is not str or not 0 < len(record["reason"]) <= 8192):
            raise ValueError("branch refusal must not carry a scientific claim")
    else:
        raise ValueError("invalid branch result status")
    if record["source"] != source_id(code) or record["record_id"] != branch_record_id(record):
        raise ValueError("branch source binding or record identifier mismatch")
    return memberships, witness


__all__ = ["parse_record", "WorkLimitExceeded"]
