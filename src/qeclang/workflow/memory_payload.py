"""Bounded memory-pair syntax. Fingerprint binding and decoder replay are separate."""
from .json_input import JSONLimitExceeded, integer, validate_json_data
from .signatures import _DIGEST, _WORD, require_fields


_COSTS = ("site_draws", "frame_bits", "validation_work", "branch_bits", "total_nodes",
          "bp_work", "osd_work")


def _request(value, n):
    from qeclang.experiments.memory_pair.model import MemoryPairLimits, _request as parse

    request = parse(value, MemoryPairLimits())
    for arm in ("source", "target"):
        branch = request[arm]
        if branch is not None and branch["max_weight"] > n:
            raise ValueError("memory-pair branch weight exceeds physical width")
    return request


def _counters(block, names):
    require_fields(block, names)
    for key, value in block.items():
        integer(value, key)


def _sectors(value, request):
    from qeclang.experiments.memory_pair.trace import ARMS, SECTORS, _BP, _KEYS, _SEARCH

    require_fields(value, ARMS)
    trials = request["trials"]
    for arm in ARMS:
        require_fields(value[arm], SECTORS)
        branch = request[arm]
        for counters in value[arm].values():
            _counters(counters, _KEYS)
            stalls = sum(counters[k] for k in ("osd0", "not_converged", "fallback_limit"))
            attempts = sum(counters[k] for k in _SEARCH)
            if (sum(counters[k] for k in _BP) != trials
                    or counters["iterations"] > trials * request["iterations"]
                    or attempts != (stalls if branch else 0)
                    or counters["replaced"] > counters["found"]
                    or counters["peak_nodes"] > (branch["max_nodes"] if branch else 0)
                    or not counters["peak_nodes"] <= counters["nodes"] <= attempts * counters["peak_nodes"]):
                raise ValueError("inconsistent memory-pair sector counters")


def _word(text, width, *, max_axis=None):
    if type(text) is not str or not _WORD.fullmatch(text):
        raise ValueError("expected canonical lowercase hexadecimal memory-pair word")
    bits = 4 * (len(text) - 3) + int(text[2], 16).bit_length()
    if width is not None and bits > width:
        raise ValueError("memory-pair word exceeds its presentation width")
    if max_axis is not None and bits > max_axis:
        raise JSONLimitExceeded("memory-pair syndrome exceeds max_axis")


def _pauli(record, n):
    require_fields(record, ("x", "z"))
    for word in record.values():
        _word(word, n)


def _outcomes(receipt, n, trials, shapes, max_axis):
    from qeclang.decoding._comparison import _OUTCOMES

    cells = receipt["outcomes"]
    require_fields(cells, _OUTCOMES)
    for row in cells.values():
        _counters(row, _OUTCOMES)
    if sum(sum(row.values()) for row in cells.values()) != trials:
        raise ValueError("memory-pair outcome total differs from trial count")
    discordant = sum(cells[a][b] for a in _OUTCOMES for b in _OUTCOMES
                     if (a == "success") != (b == "success"))
    sample = receipt["first_discordance"]
    if not discordant:
        if sample is not None:
            raise ValueError("memory-pair outcomes have no discordant trial")
        return
    require_fields(sample, ("trial_index", "error", "source", "target"))
    integer(sample["trial_index"], "trial_index", maximum=trials - discordant)
    _pauli(sample["error"], n)
    for arm, (mx, mz) in zip(("source", "target"), shapes, strict=True):
        entry = sample[arm]
        require_fields(entry, ("outcome", "syndrome", "validated_correction", "residual"))
        if entry["outcome"] not in _OUTCOMES:
            raise ValueError("unknown memory-pair outcome")
        require_fields(entry["syndrome"], ("sx", "sz"))
        _word(entry["syndrome"]["sx"], mx, max_axis=max_axis)
        _word(entry["syndrome"]["sz"], mz, max_axis=max_axis)
        if entry["outcome"] == "decoder_failure":
            if entry["validated_correction"] is not None or entry["residual"] is not None:
                raise ValueError("decoder failure cannot carry an accepted correction or residual")
        else:
            _pauli(entry["validated_correction"], n)
            _pauli(entry["residual"], n)
    a, b = sample["source"]["outcome"], sample["target"]["outcome"]
    if (a == "success") == (b == "success") or not cells[a][b]:
        raise ValueError("first discordance differs from the memory-pair outcome table")


def memory_payload(value, *, max_bytes, shapes=((None, None), (None, None)), max_axis=None):
    """Validate a raw receipt after caller JSON admission, without running any decoder."""
    from qeclang.decoding._comparison import _STREAM_FORMAT
    from qeclang.experiments.memory_pair import receipt
    from qeclang.experiments.memory_pair.model import MemoryPairLimits

    policy = MemoryPairLimits(max_receipt_bytes=max_bytes)
    validate_json_data(value, limits=receipt.receipt_limits(policy))
    require_fields(value, receipt._FIELDS)
    if value["schema"] != receipt.SCHEMA or value["stream_format"] != _STREAM_FORMAT:
        raise ValueError("unexpected memory-pair schema or stream format")
    for name in ("receipt_id", "source", "target", "stream_sha256", "trace_sha256"):
        if type(value[name]) is not str or not _DIGEST.fullmatch(value[name]):
            raise ValueError(f"memory-pair {name} must be a lowercase SHA-256 digest")
    n = integer(value["n"], "memory-pair width")
    if max_axis is not None and n > max_axis:
        raise JSONLimitExceeded("memory-pair width exceeds max_axis")
    integer(value["source_k"], "source_k", maximum=n)
    integer(value["target_k"], "target_k", maximum=n)
    request = _request(value["request"], n)
    _counters(value["costs"], _COSTS)
    _sectors(value["sectors"], request)
    _outcomes(value, n, request["trials"], shapes, max_axis)
    if value["receipt_id"] != receipt._digest({k: v for k, v in value.items() if k != "receipt_id"}):
        raise ValueError("incorrect memory-pair receipt digest")
    return value


def validate_memory_operation(op, args, params, limits):
    """Admit an ordered pair of CSS nodes with independently shaped check lists."""
    left, right = args
    if left.n != right.n:
        raise ValueError("memory-pair CSS presentations must have equal physical widths")
    imported = op == "css.import_memory_pair"
    require_fields(params, ("request", "receipt") if imported else ("request",))
    request = _request(params["request"], left.n)
    if imported:
        shapes = ((left.mx, left.mz), (right.mx, right.mz))
        receipt = memory_payload(params["receipt"], max_bytes=limits.max_bytes, shapes=shapes)
        if receipt["n"] != left.n or receipt["request"] != request:
            raise ValueError("imported memory-pair width or request differs from instruction")
