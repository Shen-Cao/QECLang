"""Bind decoder results to two ordered check presentations and a fixed protocol."""
from hashlib import sha256
import json

from qeclang.analysis.certificate_io import presentation_fingerprint
from qeclang.workflow.json_input import JSONLimitExceeded, JSONLimits, canonical_json, measure_json_data
from .model import MemoryPairLimitExceeded, costs


SCHEMA = "qeclang.memory_pair_receipt.v1"
_FIELDS = {"schema", "receipt_id", "source", "target", "request", "costs", "trace_sha256", "sectors",
           "n", "source_k", "target_k", "stream_format", "stream_sha256", "outcomes", "first_discordance"}


class InvalidMemoryPairReceipt(ValueError):
    """The submitted measurement did not match the request or the independent replay."""


def receipt_limits(limits):
    return JSONLimits(max_bytes=limits.max_receipt_bytes, max_payload_items=4096, max_payload_depth=12,
                      max_string_length=limits.max_receipt_bytes, max_integer_bits=256)


def _digest(fields):
    payload = canonical_json(fields).encode("ascii")
    return sha256(b"qeclang.memory_pair_receipt.v1\0" + payload).hexdigest()


def _measure(data, limits):
    try:
        measure_json_data(data, limits=receipt_limits(limits))
    except JSONLimitExceeded as exc:
        raise MemoryPairLimitExceeded(f"memory pair receipt exceeds admission limits: {exc}") from exc


def assemble(source, target, request, result, trace):
    fields = {k: result[k] for k in ("source", "target", "source_k", "target_k", "n", "stream_format",
                                     "stream_sha256", "outcomes", "first_discordance")}
    fields.update(schema=SCHEMA, request=request, costs=costs(source, target, request),
                  trace_sha256=trace.finish(request), sectors=trace.sectors)
    return {**fields, "receipt_id": _digest(fields)}


def release(source, target, request, result, trace, limits):
    record = assemble(source, target, request, result, trace)
    _measure(record, limits)
    return record


def snapshot(source, target, request, receipt, limits):
    """Check bounded input and external bindings before doing any decoder work."""
    try:
        _measure(receipt, limits)
        if type(receipt) is not dict or receipt.keys() != _FIELDS or receipt["schema"] != SCHEMA:
            raise InvalidMemoryPairReceipt("expected the exact memory pair receipt fields")
        encoded = canonical_json(receipt)
        record = json.loads(encoded)
        digest = record.pop("receipt_id")
        if _digest(record) != digest:
            raise InvalidMemoryPairReceipt("incorrect receipt digest")
        if canonical_json(record["request"]) != canonical_json(request):
            raise InvalidMemoryPairReceipt("request differs from the supplied experiment")
        if (record["source"] != presentation_fingerprint(source)
                or record["target"] != presentation_fingerprint(target)):
            raise InvalidMemoryPairReceipt("receipt names different ordered presentations")
        if canonical_json(record["costs"]) != canonical_json(costs(source, target, request)):
            raise InvalidMemoryPairReceipt("resource claims differ from the experiment")
        return encoded
    except (InvalidMemoryPairReceipt, MemoryPairLimitExceeded):
        raise
    except (TypeError, ValueError, RecursionError) as exc:
        raise InvalidMemoryPairReceipt("invalid receipt data") from exc
