"""Checkout binding for bounded workflow JSON, sealed records and CLI diagnostics."""

import argparse
from hashlib import sha256

from evidence_runtime import Rejection, body, deliver, require, send
from qeclang.workflow.json_input import JSONLimitExceeded, canonical_json, loads_json


def wire(obj):
    return canonical_json(obj).encode("ascii")


def equal(a, b, reason, status="malformed"):
    # Numeric comparisons in Python otherwise conflate true, 1 and 1.0.
    require(wire(a) == wire(b), reason, status)


def read(raw, limits):
    require(type(raw) is bytes, "immutable_input")
    try:
        obj = loads_json(raw, limits=limits)
    except JSONLimitExceeded as exc:
        raise Rejection("json_limit", "budget_exhausted") from exc
    except ValueError as exc:
        raise Rejection("invalid_json") from exc
    require(wire(obj) == raw, "noncanonical")
    return obj


def digest(data):
    return sha256(wire(data)).hexdigest()


def envelope(schema, body):
    record = dict(schema=schema, body=body)
    return wire({**record, "sha256": digest(record)})


def strict_body(raw, limits, schema):
    return body(read(raw, limits), schema, digest=digest, strict_schema=True)


def reject(status, reason):
    try:
        send(2, wire(dict(status=status, violation=reason)) + b"\n")
    except OSError:
        pass
    return 1


class ExitParser(argparse.ArgumentParser):
    def error(self, message):
        reject("malformed", "arguments")
        self.exit(2)


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Rejection("arguments")


def run_offline(operation, *, timeout_is_interruption):
    try:
        data = operation()
    except Rejection as exc:
        return reject(exc.status, exc.reason)
    except TimeoutError:
        return reject("timeout", "interrupted")
    except OSError:
        return reject("input_io", "unreadable")
    except Exception:
        return reject("execution_failed", "unexpected")
    return deliver(data, reject=reject, timeout_is_interruption=timeout_is_interruption)
