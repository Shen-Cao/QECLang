"""Byte-level evidence primitives. Admission order and replay belong to each caller."""

from hashlib import sha256
import os
import re


class Rejection(ValueError):
    """Public diagnostic made only of static labels."""

    def __init__(self, reason, status="malformed"):
        super().__init__(reason)
        self.status = status
        self.reason = reason


def require(condition, reason, status="malformed"):
    if not condition:
        raise Rejection(reason, status)


def fields(obj, names, reason):
    require(type(obj) is dict and set(obj) == set(names.split()), reason)


def snapshot(path, limits):
    """Leave the overflow byte for the caller's length check or decoder."""
    with path.open("rb") as stream:
        return stream.read(limits.max_bytes + 1)


def request(limit, ceiling, pin):
    require(type(limit) is int and 0 <= limit <= ceiling, "limit")
    require(type(pin) is str and re.fullmatch("[0-9a-f]{64}", pin), "pin")


def bind(raw, pin):
    require(sha256(raw).hexdigest() == pin, "binding")


def pinned_example(path, limits, pin):
    raw = snapshot(path, limits)
    require(len(raw) <= limits.max_bytes, "json_limit", "budget_exhausted")
    require(sha256(raw).hexdigest() == pin, "example_digest")
    return raw


def body(obj, schema, *, digest, strict_schema):
    """Check the inner seal of an already admitted object, independent of its file pin."""
    fields(obj, "schema body sha256", "envelope")
    if strict_schema:
        require(type(obj["schema"]) is str, "schema")
    require(obj["schema"] == schema, "schema", "unsupported")
    require(obj["sha256"] == digest(dict(schema=schema, body=obj["body"])), "digest")
    return obj["body"]


def receipt(pin, submitted, expected):
    """The caller supplies the complete inspection bytes from a fresh replay."""
    require(submitted == expected, "inspection_mismatch", "invalid_candidate")
    return dict(status="checked", candidate=pin, inspection=sha256(expected).hexdigest())


def send(fd, data):
    rest = memoryview(data)
    while rest:
        sent = os.write(fd, rest)
        if sent <= 0:
            raise OSError
        rest = rest[sent:]


def deliver(data, *, reject, timeout_is_interruption):
    try:
        send(1, data)
    except TimeoutError:
        if timeout_is_interruption:
            return reject("timeout", "interrupted")
        return reject("output_io", "delivery")
    except OSError:
        return reject("output_io", "delivery")
    return 0
