"""Portable Steane profile. The offline reader never imports qldpc or runs a producer."""

from platform import python_version

from qeclang.evidence import digest, inspect, make_request, produce
from qeclang.evidence.protocol import (
    ASSUMPTIONS,
    MAX_WORK,
    RECORD,
    admit,
    fields,
    integer,
    require,
)
from qeclang.catalog.references import build_reference
from . import qldpc_050 as adapter
from . import qldpc as legacy

SCHEMA = "qeclang.qldpc.steane.v1"
VERSIONS = (legacy.TESTED_QLDPC_VERSION, adapter.VERSION)
STAGES = ("S0", "S1", "S2")


def _requests(stage):
    require(stage in STAGES, "unknown stage")
    css = adapter.packed(build_reference("steane"))
    source = digest({"case": "steane", "css": css})
    requests = {
        s: make_request(css, source=source, node="scalar_" + s, sector=s, through=0, candidates=0)
        for s in ("xz" if stage == "S2" else "x")
    }
    if stage != "S0":
        requests["local"] = make_request(
            css,
            source=source,
            node="local_" + stage,
            sector="both" if stage == "S2" else "x",
            through=2 if stage == "S2" else 0,
            required=["upper"],
        )
    return requests


def _call(request, version):
    code = build_reference("steane")
    sector = request["sector"]
    budget = adapter.plan(code)
    if version == adapter.VERSION:
        result = adapter.observe(code, sector)
        value = result["value"]
        kind = result["return_type"]
        after = result["after"]
    else:
        # This branch is confined to the original, independently pinned environment.
        foreign = legacy.to_qldpc(code)
        require(adapter.packed(legacy.from_qldpc(foreign)) == request["input"], "changed ordering")
        pauli = sector.upper()
        require(foreign.get_distance_if_known(pauli) is None, "legacy cached value")
        value = foreign.get_distance_exact(pauli, method="brute_force", cutoff=0)
        kind = type(value).__name__
        after = foreign.get_distance_if_known(pauli)
    require(type(value) is int and 1 <= value <= code.n and after == value, "invalid scalar")
    return dict(
        source=digest(request),
        sector=sector,
        version=version,
        return_type=kind,
        object_type="CSSCode",
        method="brute_force",
        resolved="brute_force",
        cutoff=0,
        before=None,
        after=after,
        value=value,
        guarantee="producer_exact",
        candidates=budget["candidates"][sector],
        limits=vars(adapter.Limits()),
    )


def _record(q, call, environment):
    # Scalar observations carry no proof. A separate reference node supplies evidence.
    s = call["sector"]
    value = call["value"]
    artifact = dict(origin=digest(q), target=q["input"], permutation=q["permutation"], proofs={})
    return dict(
        schema=RECORD,
        request=digest(q),
        status="completed",
        producer=dict(
            name="qldpc",
            version=call["version"],
            environment=environment,
            method="brute_force",
            cutoff=0,
            cache=False,
        ),
        assumptions=list(ASSUMPTIONS),
        artifact=artifact,
        edge=[q["expected"], digest(artifact)],
        reported={s: dict(lower=value, upper=value, exact=value)},
        assurance="producer_computed",
    )


def export_steane(stage, *, version):
    """Produce one explicitly scoped stage in its installed pinned environment."""
    require(version in VERSIONS, "unsupported release")
    requests = _requests(stage)
    nodes = {}
    for name, q in requests.items():
        if name == "local":
            nodes[name] = dict(request=q, record=produce(q))
        else:
            call = _call(q, version)
            nodes[name] = dict(request=q, call=call, record=_record(q, call, python_version()))
    return dict(schema=SCHEMA, stage=stage, version=version, nodes=nodes)


def _scalar(q, node, version):
    fields(node, ("request", "call", "record"))
    call = node["call"]
    fields(
        call,
        (
            "source",
            "sector",
            "version",
            "return_type",
            "object_type",
            "method",
            "resolved",
            "cutoff",
            "before",
            "after",
            "value",
            "guarantee",
            "candidates",
            "limits",
        ),
    )
    s = q["sector"]
    value = integer(call["value"], "value", maximum=q["input"]["n"])
    require(value > 0, "invalid scalar")
    budget = adapter.plan(build_reference("steane"))
    expected = dict(
        source=digest(q),
        sector=s,
        version=version,
        return_type="int",
        object_type="CSSCode",
        method="brute_force",
        resolved="brute_force",
        cutoff=0,
        before=None,
        after=value,
        value=value,
        guarantee="producer_exact",
        candidates=budget["candidates"][s],
        limits=vars(adapter.Limits()),
    )
    require(digest(call) == digest(expected), "foreign call binding")
    r = node["record"]
    require(type(r) is dict and type(r.get("producer")) is dict, "missing scalar record")
    require(
        digest(r) == digest(_record(q, call, r["producer"].get("environment"))),
        "foreign record binding",
    )
    return value


def read_steane(bundle, *, stage, version, max_work=MAX_WORK):
    """Rebind every node to the expected stage and release. Return no joint producer claim."""
    result = dict(status="verification_failed", predicates={}, reported={}, checks={})
    try:
        remaining = integer(max_work, "max_work", maximum=MAX_WORK)
        data = admit(bundle)
        fields(data, ("schema", "version", "stage", "nodes"))
        require(
            version in VERSIONS
            and data["schema"] == SCHEMA
            and data["version"] == version
            and data["stage"] == stage,
            "wrong profile, version or stage",
        )
        requests = _requests(stage)
        fields(data["nodes"], requests)
        claims = {}
        bounds = {}
        checks = {}
        # Scalar nodes have no proofs and cost one fixed verification unit each.
        # The unique local node is last and gets the remainder.
        for name, q in requests.items():
            node = data["nodes"][name]
            require(type(node) is dict and digest(node.get("request")) == digest(q), "wrong source")
            if name == "local":
                fields(node, ("request", "record"))
            else:
                claims[name] = _scalar(q, node, version)
            report = inspect(q, node["record"], max_work=remaining)
            if report["status"] == "budget_exhausted":
                return result | dict(status="budget_exhausted")
            require(report["status"] in ("partial", "checked"), report.get("reason", "failed node"))
            checks[name] = dict(
                status=report["status"],
                record=report["record"],
                verified=report["verified"],
                trusted=report["trusted"],
                unchecked=report["unchecked"],
            )
            if name == "local":
                r = node["record"]
                require(
                    r["producer"]["name"] == "qeclang.reference"
                    and r["producer"]["version"] == "1"
                    and r["producer"]["method"] == "span/support"
                    and r["producer"]["cache"] is False
                    and r["assurance"] == "producer_computed"
                    and r["status"] == "completed",
                    "wrong evidence producer",
                )
                bounds = {
                    p["predicate"]: p["value"]
                    for p in report["predicates"]
                    if p["predicate"] in ("x", "z", "full")
                }
            else:
                remaining -= 1
        conflicts = [
            s
            for s, v in claims.items()
            if s in bounds and not bounds[s].get("lower", 1) <= v <= bounds[s].get("upper", 7)
        ]
        result.update(reported=claims, checks=checks, conflicts=conflicts)
        if conflicts:
            return result | dict(status="quarantined", independent_bounds=bounds)
        status = checks["local"]["status"] if bounds else "observed"
        return result | dict(status=status, predicates=bounds)
    except (ValueError, TypeError) as error:
        return result | dict(reason=str(error))
