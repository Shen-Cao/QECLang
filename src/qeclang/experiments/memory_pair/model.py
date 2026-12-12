"""Strict fixed-sample CSS memory requests and deterministic admission costs."""
from collections import Counter
from dataclasses import dataclass, fields, replace

from qeclang.algebra.binary import set_bits
from qeclang.decoding.matched import MatchedDecodingLimits, MatchedDecodingLimitExceeded, _check_inputs
from qeclang.workflow.json_input import JSONLimitExceeded, JSONLimits, integer, validate_json_data


REQUEST_SCHEMA = "qeclang.memory_pair.v1"
REQUEST_LIMITS = JSONLimits(max_bytes=4096, max_payload_items=64, max_payload_depth=3,
                            max_integer_bits=64, max_string_length=128)
_FIELDS = ("schema", "probability_ppm", "confidence_ppm", "trials", "seed", "iterations",
           "osd_bits", "source", "target")


class MemoryPairLimitExceeded(MatchedDecodingLimitExceeded):
    """A workload, payload or shape cap refused the experiment."""


@dataclass(frozen=True)
class MemoryPairLimits(MatchedDecodingLimits):
    """Resource limits for both experiment production and replay.

    Branch bits apply to each enabled sector. Total nodes, BP work and OSD
    work accumulate across both arms and all trials, even when a particular
    shot would converge without fallback.
    """
    max_branch_bits: int = 8_000_000
    max_total_nodes: int = 10_000_000
    max_bp_work: int = 500_000_000
    max_osd_work: int = 100_000_000
    max_receipt_bytes: int = 131_072

    def matched(self):
        return MatchedDecodingLimits(**{f.name: getattr(self, f.name) for f in fields(MatchedDecodingLimits)})


def _request(data, limits):
    wire = replace(REQUEST_LIMITS, max_bytes=min(REQUEST_LIMITS.max_bytes, limits.max_receipt_bytes))
    validate_json_data(data, limits=wire)
    if type(data) is not dict or data.keys() != set(_FIELDS) or data["schema"] != REQUEST_SCHEMA:
        raise ValueError("unexpected memory-pair schema or request fields")
    out = {key: data[key] for key in _FIELDS}
    for key, maximum in (("probability_ppm", 1_000_000), ("confidence_ppm", 999_999),
                         ("trials", 2**53-1), ("seed", 2**63-1), ("iterations", None), ("osd_bits", None)):
        integer(out[key], key, maximum=maximum)
    if not out["confidence_ppm"] or not out["trials"]:
        raise ValueError("confidence_ppm and trials must be positive")
    for arm in ("source", "target"):
        branch = out[arm]
        if branch is not None:
            if type(branch) is not dict or branch.keys() != {"max_weight", "max_nodes"}:
                raise ValueError(f"{arm} requires null or exactly max_weight and max_nodes")
            out[arm] = {k: integer(branch[k], k) for k in ("max_weight", "max_nodes")}
    return out


def _validation(code):
    """Match sparse CSS validation's row, edge and shared-site incidence visits."""
    hx, hz = code.hx, code.hz
    degree = Counter(j for row in hz.rows for j in set_bits(row))
    return hx.nrows + hz.nrows + hx.nnz + hz.nnz + sum(degree[j] for row in hx.rows for j in set_bits(row))


def costs(source, target, request):
    """Return count and payload proxies for an admitted request, without allocating decoder state."""
    trials = request["trials"]
    frame = validation = payload = nodes = bp = osd = 0
    for arm, code in (("source", source), ("target", target)):
        n = code.n
        frame = max(frame, n*(code.hx.nrows + code.hz.nrows) + 2*n*n)
        validation = max(validation, _validation(code))
        branch = request[arm]
        for checks in (code.hx, code.hz):
            m = checks.nrows
            bp += (n + m + checks.nnz)*(request["iterations"] + 1)
            osd += min(request["osd_bits"], m*(n+1))
            if branch is not None:
                nodes += branch["max_nodes"]
                # BranchDecoder reserves both incidence directions and one frame per depth.
                width = max(map(int.bit_count, checks.rows), default=0)
                frame_size = 2*n + m + width*n.bit_length()
                payload = max(payload, 2*m*n + (branch["max_weight"]+1)*frame_size)
    return dict(site_draws=trials*source.n, frame_bits=frame, validation_work=validation,
                branch_bits=payload, total_nodes=nodes*trials, bp_work=bp*trials, osd_work=osd*trials)


def admit(source, target, request, limits):
    """Validate both ordered packed presentations and return a detached request."""
    if not isinstance(limits, MemoryPairLimits):
        raise TypeError("expected MemoryPairLimits")
    try:
        data = _request(request, limits)
        _check_inputs(source, target, data["probability_ppm"]/1_000_000, data["trials"], data["seed"],
                      data["iterations"], data["confidence_ppm"]/1_000_000, limits.matched())
    except (JSONLimitExceeded, MatchedDecodingLimitExceeded) as exc:
        raise MemoryPairLimitExceeded(str(exc)) from exc
    for arm in ("source", "target"):
        if data[arm] is not None and data[arm]["max_weight"] > source.n:
            raise ValueError(f"{arm} max_weight exceeds the physical width")
    for key, amount in {"osd_bits": data["osd_bits"], **costs(source, target, data)}.items():
        if amount > getattr(limits, "max_" + key):
            raise MemoryPairLimitExceeded(f"memory pair exceeds max_{key} (requires {amount})")
    return data


__all__ = ["REQUEST_SCHEMA", "REQUEST_LIMITS", "MemoryPairLimits", "MemoryPairLimitExceeded", "admit", "costs"]
