"""Bounded admission and orientation of explicit CSS metric relations.

Historical counters and the producer's decision are not mathematical assurance.
This helper binds presentations and checks syntax; the emitted workflow must
independently verify both metric-preserving edges.
"""
from dataclasses import fields

from qeclang.analysis.certificate_io import presentation_fingerprint
from qeclang.workflow.json_input import JSONLimits, validate_json_data
from qeclang.workflow.row_equivalence import validate_map_supports
from .protocol import EvidenceStoreLimitExceeded, validate_key

PAIR_SCHEMA = "qeclang.css_permutation.v1"
METRIC_SCHEMA = "qeclang.css_metric_relation.v1"
_METRIC_FIELDS = frozenset(("schema", "source", "target", "permutation", "maps"))
PAIR_SCOPE = "positive_binary_css_fixed_sector_site_permutations"
_FIELDS = frozenset(("schema", "scope", "source", "target", "status", "permutation", "maps",
                    "nodes", "steps", "leaf_tests", "map_indices", "complete_in_scope",
                    "exhaustive", "reason", "limits"))
_LIMIT_FIELDS = frozenset(("max_nodes", "max_steps", "max_axis", "max_matrix_bits",
                          "max_map_bits", "max_map_indices"))
_MAP_FIELDS = frozenset(("x_forward", "x_reverse", "z_forward", "z_reverse"))


def _counter(value):
    if type(value) is not int or value < 0:
        raise ValueError("pair-report counters and limit hints must be nonnegative integers")


def _json_admission(report, limits):
    reader = limits.inspection.artifacts
    policy = JSONLimits(**{item.name: min(getattr(limits.program, item.name), getattr(reader, item.name))
                           for item in fields(JSONLimits)})
    validate_json_data(report, limits=policy)


def admit_pair_report(report, target, limits):
    """Check an entire report under caller policies before any archive read."""
    _json_admission(report, limits)
    if type(report) is not dict or len(report) != len(_FIELDS) or set(report) != _FIELDS:
        raise ValueError("pair report fields do not match qeclang.css_permutation.v1")
    if report["schema"] != PAIR_SCHEMA or report["scope"] != PAIR_SCOPE:
        raise ValueError("unsupported pair report schema or physical/sector scope")
    if (report["status"] != "verified" or report["complete_in_scope"] is not True
            or report["exhaustive"] is not False):
        raise ValueError("distance reuse requires a verified positive pair decision")
    if type(report["reason"]) is not str or not report["reason"]:
        raise ValueError("pair report requires a textual decision explanation")
    for key in ("nodes", "steps", "leaf_tests", "map_indices"):
        _counter(report[key])
    hints = report["limits"]
    if type(hints) is not dict or set(hints) != _LIMIT_FIELDS:
        raise ValueError("pair report has invalid historical limit fields")
    for value in hints.values():
        _counter(value)
    _admit_mapping(report, target, limits)


def admit_metric_relation(report, target, limits):
    """Admit algorithm-independent relation syntax, without trusting equations."""
    _json_admission(report, limits)
    if (type(report) is not dict or set(report) != _METRIC_FIELDS
            or report["schema"] != METRIC_SCHEMA):
        raise ValueError("metric relation fields do not match qeclang.css_metric_relation.v1")
    _admit_mapping(report, target, limits)


def _admit_mapping(report, target, limits):
    validate_key(report["source"])
    validate_key(report["target"])
    if presentation_fingerprint(target) not in (report["source"], report["target"]):
        raise ValueError("metric relation is not bound to the actual reuse target")
    permutation = report["permutation"]
    if (type(permutation) is not list or len(permutation) != target.n
            or any(type(site) is not int or not 0 <= site < target.n for site in permutation)
            or len(set(permutation)) != target.n):
        raise ValueError("metric relation permutation must be a physical-site bijection")
    maps = report["maps"]
    if (type(maps) is not dict or set(maps) != _MAP_FIELDS
            or any(type(rows) is not list or any(type(row) is not list for row in rows)
                   for rows in maps.values())):
        raise ValueError("metric relation requires four arrays of generator-index supports")
    if sum(len(row) for rows in maps.values() for row in rows) > limits.program.max_map_entries:
        raise EvidenceStoreLimitExceeded("metric relation exceeds the caller's map-entry budget")
    validate_map_supports(maps, (len(maps["x_reverse"]), len(maps["z_reverse"])),
                          (len(maps["x_forward"]), len(maps["z_forward"])))


def orient_pair_report(report, source, target, limits):
    """Orient source→permuted-source→target without search or elimination.

    Reverse use applies the inverse physical permutation to the archived target
    and swaps forward/reverse generator coefficients. Generator indices retain
    row order because physical relabeling commutes with row combinations.
    """
    subject, destination = presentation_fingerprint(source), presentation_fingerprint(target)
    if (subject, destination) == (report["source"], report["target"]):
        permutation = list(report["permutation"])
        maps = report["maps"]
    elif (subject, destination) == (report["target"], report["source"]):
        permutation = [0] * source.n
        for old, new in enumerate(report["permutation"]):
            permutation[new] = old
        maps = {f"{sector}_{direction}": report["maps"][f"{sector}_{opposite}"]
                for sector in ("x", "z")
                for direction, opposite in (("forward", "reverse"), ("reverse", "forward"))}
    else:
        raise ValueError("pair report does not bind the actual archived source and reuse target")
    validate_map_supports(maps, (source.hx.nrows, source.hz.nrows),
                          (target.hx.nrows, target.hz.nrows),
                          max_rows=limits.program.max_payload_items,
                          max_indices=limits.program.max_map_entries)
    return permutation, {key: [list(row) for row in rows] for key, rows in maps.items()}


__all__ = ["PAIR_SCHEMA", "METRIC_SCHEMA", "admit_pair_report", "admit_metric_relation", "orient_pair_report"]
