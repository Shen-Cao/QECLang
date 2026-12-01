"""Strict bounded syntax admission for native low-weight proof records."""
import re

from qeclang.algebra.polynomial import WorkLimitExceeded
from qeclang.analysis.certificates import LogicalWitness
from .low_weight_support import (FIELDS, LOW_WEIGHT_SCHEMA, LOW_WEIGHT_SCHEMA_V2,
                                 LOW_WEIGHT_SCHEMA_V3, base_budget, request)
from .low_weight_half import capped_half_support_rows
from .low_weight_three import MEMBERSHIP_ROW_BITS


def _keys(value, names):
    if type(value) is not dict or len(value) != len(names) or set(value) != set(names):
        raise ValueError("invalid low-weight record fields")


def _integer(value):
    if type(value) is not int or value < 0 or value.bit_length() > 4096:
        raise ValueError("low-weight counters/indices must be bounded nonnegative integers")
    return value


def _witness(record, code, sector, through):
    _keys(record, ("schema", "source", "kind", "claim", "certificate"))
    if record["schema"] != "qeclang.certificate.v1" or record["kind"] != "css_logical":
        raise ValueError("counterexample requires a CSS logical certificate")
    if type(record["source"]) is not str or re.fullmatch(r"[0-9a-f]{64}", record["source"]) is None:
        raise ValueError("counterexample source must be a bounded presentation fingerprint")
    payload = record["certificate"]
    _keys(payload, ("sector", "operator", "dual", "weight"))
    weight = _integer(payload["weight"])
    if payload["sector"] != sector or not 1 <= weight <= through:
        raise ValueError("counterexample sector/weight differs from requested layers")
    _keys(record["claim"], ("sector", "distance_upper_bound"))
    if (_integer(record["claim"]["distance_upper_bound"]) != weight or
            record["claim"]["sector"] != sector):
        raise ValueError("counterexample claim differs from its certificate")
    words = []
    for name in ("operator", "dual"):
        word = payload[name]
        if (type(word) is not str or len(word) > max(1, (code.n + 3) // 4) + 2 or
                re.fullmatch(r"0x(?:0|[1-9a-f][0-9a-f]*)", word) is None):
            raise ValueError("invalid or oversized counterexample word")
        value = int(word, 16)
        if value.bit_length() > code.n:
            raise ValueError("counterexample word exceeds physical width")
        words.append(value)
    return LogicalWitness(sector, *words, weight)


def _record(record, code, limits, meter):
    _keys(record, FIELDS)
    if record["schema"] not in (LOW_WEIGHT_SCHEMA, LOW_WEIGHT_SCHEMA_V2, LOW_WEIGHT_SCHEMA_V3):
        raise ValueError("unsupported low-weight schema")
    for key in ("source", "record_id"):
        if type(record[key]) is not str or re.fullmatch(r"[0-9a-f]{64}", record[key]) is None:
            raise ValueError("invalid low-weight source or record identifier")
    request(record["sector"], record["through"])
    expected_schema = (LOW_WEIGHT_SCHEMA_V3 if record["through"] >= 4 else
                       LOW_WEIGHT_SCHEMA_V2 if record["through"] == 3 else LOW_WEIGHT_SCHEMA)
    if record["schema"] != expected_schema:
        raise ValueError("low-weight schema and exclusion depth disagree")
    _integer(record["steps"])
    status, claim = record["status"], record["claim"]
    same = code.hx if record["sector"] == "x" else code.hz
    indices, witness = 0, None
    if status == "excluded":
        _keys(claim, ("predicate", "through"))
        if (claim["predicate"] != "nontrivial_weight_exclusion" or type(claim["through"]) is not int
                or claim["through"] != record["through"] or record["witness"] is not None
                or record["reason"] is not None or type(record["memberships"]) is not list):
            raise ValueError("invalid exclusion claim")
        row_bits = MEMBERSHIP_ROW_BITS * len(record["memberships"]) if record["through"] >= 3 else 0
        if record["through"] >= 3 and base_budget(code, limits) + row_bits > limits["max_bits"]:
            raise WorkLimitExceeded("membership result rows exceed max_bits")
        maximum_rows = (capped_half_support_rows(code.n, record["through"],
                                                len(record["memberships"]), meter=meter)
                        if record["through"] >= 4 else code.n if record["through"] < 3
                        else code.n + code.n * (code.n - 1) // 6)
        if len(record["memberships"]) > maximum_rows:
            raise ValueError("too many low-weight membership obligations")
        for support in record["memberships"]:
            meter.charge()
            if type(support) is not list or len(support) > same.nrows:
                raise ValueError("membership coefficients require canonical support arrays")
            indices += len(support)
            if indices > limits["max_indices"]:
                raise WorkLimitExceeded("membership proof exceeds max_indices")
            if (record["through"] >= 3 and base_budget(code, limits) + row_bits
                    + indices * max(1, same.nrows.bit_length()) > limits["max_bits"]):
                raise WorkLimitExceeded("membership result payload exceeds max_bits")
            previous = -1
            for index in support:
                meter.charge()
                if not previous < _integer(index) < same.nrows:
                    raise ValueError("membership indices must be distinct, increasing and in range")
                previous = index
    elif status == "found":
        _keys(claim, ("predicate", "upper_bound"))
        if record["through"] >= 4 and base_budget(code, limits) + 4 * code.n > limits["max_bits"]:
            raise WorkLimitExceeded("counterexample word payload exceeds max_bits")
        witness = _witness(record["witness"], code, record["sector"], record["through"])
        if record["witness"]["source"] != record["source"]:
            raise ValueError("counterexample has a different source binding")
        if (claim["predicate"] != "distance_upper_bound" or _integer(claim["upper_bound"]) != witness.weight
                or record["memberships"] is not None or record["reason"] is not None):
            raise ValueError("invalid counterexample claim")
    elif status == "budget_exhausted":
        if (claim is not None or record["memberships"] is not None or record["witness"] is not None
                or type(record["reason"]) is not str or not 0 < len(record["reason"]) <= 8192):
            raise ValueError("refusal must not carry a scientific claim")
    else:
        raise ValueError("invalid low-weight status")
    row_bits = (MEMBERSHIP_ROW_BITS * len(record["memberships"])
                if status == "excluded" and record["through"] >= 3 else 0)
    return row_bits + indices * max(1, same.nrows.bit_length()), witness
