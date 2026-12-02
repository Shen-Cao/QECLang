"""Inspect sparse binomial residuals by winding physical Euler trails."""
from dataclasses import asdict, dataclass

from qeclang.algebra.polynomial import WorkLimitExceeded
from qeclang.constructions import LiftedProduct
from ..binomial_distance import BinomialLimits, check_binomial_distance
from ..binomial_product_winding import physical_graph
from ..binomial_winding import validate_site
from . import BinomialResidualLimits, PAULI_SCHEMA, SCHEMA
from .euler_check import canonical_basis, logical_components


_FACTS = ("basis", "weight", "syndrome", "classification", "logical_components")
_FIELDS = {"schema", "status", "reason", "source", "distance_certificate", "error", "correction",
           "usage", "limits", *_FACTS}


class _Reader:
    def __init__(self, limits):
        self.limits = limits
        self.usage = dict(steps=0, input_sites=0, residual_sites=0, coordinate_steps=0, located_vertices=0)

    def charge(self):
        if self.usage["steps"] >= self.limits.max_steps:
            raise WorkLimitExceeded("Euler residual inspection exceeds max_steps")
        self.usage["steps"] += 1

    def coordinates(self, count):
        if count > self.limits.max_coordinate_steps-self.usage["coordinate_steps"]:
            raise WorkLimitExceeded("Euler residual inspection exceeds max_coordinate_steps")
        self.usage["coordinate_steps"] += count


def _same(actual, expected):
    """Compare admitted-size results, distinguishing integer/bool and list/object types."""
    if type(actual) is not type(expected):
        return False
    if type(expected) is list:
        return len(actual) == len(expected) and all(_same(a, b) for a, b in zip(actual, expected))
    if type(expected) is dict:
        return (len(actual) == len(expected) and
                all(k in actual and _same(actual[k], v) for k, v in expected.items()))
    return actual == expected


def _envelope(receipt, work):
    if (type(receipt) is not dict or len(receipt) != len(_FIELDS) or set(receipt) != _FIELDS
            or receipt["schema"] != SCHEMA):
        raise ValueError("unsupported binomial residual schema or fields")
    # Historical counters and limits are data. All scientific admission below
    # uses the caller's independent policy and charges the reader's own work.
    for values, keys in ((receipt["limits"], tuple(asdict(work.limits))), (receipt["usage"], tuple(work.usage))):
        if (type(values) is not dict or len(values) != len(keys)
                or any(type(values.get(k)) is not int or not 0 <= values[k] < 2**63 for k in keys)):
            raise ValueError("malformed residual producer accounting metadata")
    if receipt["status"] == "checked":
        if receipt["reason"] is not None:
            raise ValueError("checked residual cannot carry a refusal reason")
        return True
    no_proof = ("error", "correction", "distance_certificate", *_FACTS)
    if (receipt["status"] not in ("budget_exhausted", "invalid_record", "unsupported")
            or type(receipt["reason"]) is not str or not receipt["reason"]
            or any(receipt[key] is not None for key in no_proof)):
        raise ValueError("a refused residual cannot carry a partial scientific claim")
    source = receipt["source"]
    if source is not None and (type(source) is not str or len(source) != 64 or
                               any(c not in "0123456789abcdef" for c in source)):
        raise ValueError("invalid source identifier in residual refusal")
    return False


def _words(error, correction, work):
    words = (error,) if correction is None else (error, correction)
    count = 0
    for word in words:
        if (type(word) is not dict or len(word) != 3 or word.get("schema") != PAULI_SCHEMA
                or type(word.get("x")) is not list or type(word.get("z")) is not list):
            raise ValueError("expected a sparse Pauli with X and Z support arrays")
        count += len(word["x"]) + len(word["z"])
    if count > work.limits.max_input_sites:
        raise WorkLimitExceeded("input Pauli supports exceed max_input_sites")
    work.usage["input_sites"] = count
    return words


def _residuals(words, volume, work):
    residuals = {}
    for sector in ("x", "z"):
        combined = set()
        for word in words:
            previous = -1
            for site in word[sector]:
                validate_site(site, previous, volume, work.limits.max_integer_bits)
                previous = site
                if site in combined:
                    combined.remove(site)
                else:
                    combined.add(site)
        residuals[sector] = sorted(combined)
    work.usage["residual_sites"] = len(residuals["z"])+len(residuals["x"])
    return residuals


@dataclass(frozen=True)
class _EulerGeometry:
    orders: tuple[int, ...]
    volume: int
    a: tuple
    b: tuple
    basis: tuple
    components: int

    @classmethod
    def from_checked_certificate(cls, lift, certificate, review, work):
        basis = canonical_basis(certificate["basis"], work)
        a, b = (tuple(sorted(seed.rows[0][0].terms)) for seed in (lift.a, lift.b))
        return cls(lift.a.orders, review["n"]//2, a, b, basis, review["k"]//2)


def _case_facts(geometry, residuals, work, *, chart=None):
    graphs, syndrome = {}, {}
    for sector, check_rows in (("x", "z_checks"), ("z", "x_checks")):
        sites = residuals[sector]
        work.coordinates(len(geometry.orders)*len(sites))
        graph = physical_graph(sites, sector, geometry.orders, geometry.volume, geometry.a, geometry.b,
                               work.limits.max_integer_bits)
        graphs[sector] = graph
        syndrome[check_rows] = sorted(v for v, incident in graph.items() if len(incident) % 2)
    components = None
    classification = "detectable"
    if not any(syndrome.values()):
        components = logical_components(graphs, residuals, geometry.orders, geometry.a, geometry.b,
                                        geometry.basis, geometry.components, work, chart=chart)
        classification = "logical" if components else "stabilizer"
    return dict(basis=[list(column) for column in geometry.basis],
                weight=len(set(residuals["x"]).union(residuals["z"])), syndrome=syndrome,
                classification=classification, logical_components=components)


def check_binomial_residual(lift, receipt, *, limits=BinomialResidualLimits()):
    """Reconstruct every reported classification field from the sparse physical input.

    The reader derives the canonical HNF from an independently checked period
    basis. It uses raw incident check labels for the syndrome. For a closed
    support it orients Euler circuits, verifies their root cosets against
    independent prefix indices, and accumulates winding classes within each
    torus. One coordinate group per factor is charged for each residual sector
    edge and each located Euler component root. Input and traversal storage
    scale with admitted edges and factors. Producer usage is historical.
    """
    if not isinstance(lift, LiftedProduct) or not isinstance(limits, BinomialResidualLimits):
        raise TypeError("expected a LiftedProduct and BinomialResidualLimits")
    work = _Reader(limits)
    result = dict(schema="qeclang.binomial_residual_inspection.v1", status="invalid_record",
                  reason=None, source=None, usage=work.usage, limits=asdict(limits), **dict.fromkeys(_FACTS))
    try:
        if not _envelope(receipt, work):
            return {**result, "status": "no_evidence", "reason": "producer retained no residual classification"}
        words = _words(receipt["error"], receipt["correction"], work)
        policy = BinomialLimits(max_integer_bits=limits.max_integer_bits,
                                max_factors=limits.max_factors, max_steps=limits.max_steps)
        review = check_binomial_distance(lift, receipt["distance_certificate"], limits=policy)
        work.usage["steps"] = review["steps"]
        if review["status"] != "checked":
            return {**result, "status": review["status"], "reason": review["reason"]}
        if receipt["source"] != review["source"]:
            raise ValueError("residual receipt is not bound to this construction")
        residuals = _residuals(words, review["n"]//2, work)
        geometry = _EulerGeometry.from_checked_certificate(lift, receipt["distance_certificate"], review, work)
        facts = _case_facts(geometry, residuals, work)
        for key, value in facts.items():
            if not _same(receipt[key], value):
                raise ValueError(f"stored residual {key} differs from its independent physical check")
        result.update(status="checked", source=review["source"], **facts)
    except WorkLimitExceeded as error:
        result.update(status="budget_exhausted", reason=str(error))
    except (ValueError, TypeError, KeyError) as error:
        result.update(status="invalid_record", reason=str(error))
    return result


__all__ = ["check_binomial_residual"]
