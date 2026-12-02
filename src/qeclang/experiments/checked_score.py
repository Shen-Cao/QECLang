"""Finite CSS ranking backed by explicit regular-action, rank and distance evidence."""
from qeclang.algebra.binary import set_bits
from qeclang.analysis.certificate_io import presentation_fingerprint, verify_certificate_record
from qeclang.constructions import LiftedProduct
from qeclang.constructions.records import fingerprint
from qeclang.io import from_dict, to_dict
from qeclang.workflow import Program, inspect_run
from qeclang.workflow.json_input import JSONLimitExceeded, JSONLimits, canonical_json, validate_json_data
from qeclang.workflow.lift_relations import check_lift, comparison_units
from .assessment import AssessmentLimits, assess_css
from .checked_score_policy import check_wire_policy


SCHEMA = "qeclang.checked_representative.v1"
_SUMMARY = ("status", "objective", "k", "pauli")
_FIELDS = {*_SUMMARY, "schema", "representative", "source", "stage", "reason", "exclusion_steps",
           "producer_status", "code", "rank_certificates", "program", "run"}
_PROOF_OPS = {"css.import_witness", "css.witness_distance", "css.import_exclusion",
              "css.combine_distance", "css.full_distance"}
_REFUSAL_ENVELOPE = JSONLimits(max_bytes=2048, max_payload_items=64,
                               max_string_length=512, max_integer_bits=4096)
_DESCRIPTION = JSONLimits(max_integer_bits=4096)


def _summary(status, k=None, pauli=None, objective=None):
    return dict(status=status, k=k, pauli=pauli, objective=objective)


def _admit_lift(lift, limits, max_units):
    if not isinstance(lift, LiftedProduct) or not isinstance(limits, AssessmentLimits):
        raise TypeError("checked selection requires a LiftedProduct and AssessmentLimits")
    if lift.a.shape != (1, 1) or lift.b.shape != (1, 1) or len(lift.a.orders) != 1:
        raise ValueError("checked selection requires scalar seeds over one cyclic factor")
    if type(max_units) is not int or max_units < 0:
        raise ValueError("max_lift_comparison_units must be a nonnegative integer")
    order = lift.a.orders[0]
    terms = sum(len(matrix.rows[0][0].terms) for matrix in (lift.a, lift.b))
    if (order.bit_length() > _DESCRIPTION.max_integer_bits or terms * 2 > _DESCRIPTION.max_payload_items
            or terms * (3 + len(str(order))) > _DESCRIPTION.max_bytes):
        raise JSONLimitExceeded("representative fingerprint exceeds the description admission limits")
    if max(lift.n, *lift.check_counts) > limits.max_axis or 5 * order**2 > limits.max_matrix_bits:
        return "input", "scalar CSS dimensions or packed validation product exceed the assessment limit"
    if comparison_units(lift) > max_units:
        return "comparison", "regular-action verification exceeds max_lift_comparison_units"
    return None


def _record(lift):
    return {**_summary("incomplete"), "schema": SCHEMA, "representative": fingerprint(lift),
            "source": None, "stage": "input", "reason": None, "producer_status": "partial",
            "exclusion_steps": 0, "code": None, "rank_certificates": {"x": None, "z": None},
            "program": None, "run": None}


def _admit_record(record, limits):
    # A fixed-size accounting slot can retain a refusal when even the empty
    # proof envelope would exceed the requested evidence JSON budget.
    if (type(record) is dict and len(record) == len(_FIELDS) and record.get("status") == "budget_exhausted"
            and record.get("producer_status") == "budget_exhausted" and record.get("source") is None
            and all(record.get(key) is None for key in ("code", "program", "run", "k", "pauli", "objective"))
            and record.get("rank_certificates") == {"x": None, "z": None}):
        validate_json_data(record, limits=_REFUSAL_ENVELOPE)
    else:
        validate_json_data(record, limits=limits.inspection.record)


def _rank_dimension(code, certs, limits, usage):
    if type(certs) is not dict or set(certs) != {"x", "z"}:
        raise ValueError("expected two sector rank-certificate slots")
    dimensions = [matrix.shape for matrix, cert in ((code.hx, certs["x"]), (code.hz, certs["z"]))
                  if cert is not None]
    if (sum(m+n+2*min(m, n) for m, n in dimensions) > limits.max_rank_rows
            or sum(m*n+2*min(m, n)*(m+n) for m, n in dimensions) > limits.max_rank_bits):
        raise JSONLimitExceeded("rank evidence exceeds assessment row or bit limits")
    rows = bits = 0
    for cert in certs.values():
        if cert is None:
            continue
        payload = cert.get("certificate") if type(cert) is dict else None
        if type(payload) is not dict or set(payload) != {"u", "v", "w", "z"}:
            raise ValueError("malformed rank factorization")
        for matrix in payload.values():
            if (type(matrix) is not dict or type(matrix.get("rows")) is not list
                    or type(matrix.get("ncols")) is not int or matrix["ncols"] < 0):
                raise ValueError("malformed rank factor")
            rows += len(matrix["rows"])
            bits += len(matrix["rows"]) * matrix["ncols"]
    if rows > limits.max_rank_rows or bits > limits.max_rank_bits:
        raise JSONLimitExceeded("supplied rank factors exceed aggregate assessment limits")
    ranks = []
    for key, matrix in (("x", code.hx), ("z", code.hz)):
        cert = certs[key]
        if cert is None:
            continue
        if (type(cert) is not dict or cert.get("kind") != "binary_rank"
                or not verify_certificate_record(matrix, cert, max_axis=limits.max_axis,
                                                 max_bits=limits.max_rank_bits)):
            raise ValueError(f"invalid {key.upper()} rank certificate for this presentation")
        ranks.append(cert["claim"]["rank"])
        usage["rank_records_verified"] += 1
    return code.n - sum(ranks) if len(ranks) == 2 else None


def _checked_interval(record, code_literal, limits, usage):
    program = Program.from_dict(record["program"])
    first = program.nodes[0] if program.nodes else None
    if (first is None or first.op != "css.literal" or first.params["code"] != code_literal
            or any(node.op not in _PROOF_OPS for node in program.nodes[1:])):
        raise ValueError("assessment program must prove distance on the supplied representative literal")
    run = record["run"]
    review = inspect_run(program, run, limits=limits.inspection, allow_prefix=True)
    usage["workflow"] = review["reader_usage"]
    if "workflow_inspection" in usage:
        usage["workflow_inspection"] = review
    usage["exclusion_verify_steps"] += review["reader_usage"]["exclusion_verify_steps"]
    if review["status"] == "budget_exhausted":
        raise JSONLimitExceeded(review["reason"])
    if review["status"] not in ("checked", "checked_prefix"):
        raise ValueError(f"invalid assessment evidence: {review['reason']}")
    if review["status"] == "checked_prefix":
        return None
    claims = [c for c in review["claims"] if c["predicate"] == "logical_distance"
              and c["node"] in program.outputs and c["sector"] == "pauli"
              and c["source"] == record["source"]]
    if not claims:
        return None
    low = max(c["lower_bound"] for c in claims)
    high = min(c["upper_bound"] for c in claims)
    if not 1 <= low <= high:
        raise ValueError("checked full-distance intervals are inconsistent")
    return {"lower_bound": low, "upper_bound": high, "status": "exact" if low == high else "bounded"}


def _usage():
    return {"rank_records_verified": 0, "exclusion_verify_steps": 0, "lift_comparison_units": 0}


def _derive(lift, record, limits, refusal, usage):
    status = "budget_exhausted" if record["producer_status"] == "budget_exhausted" else "incomplete"
    if (record["program"] is None) != (record["run"] is None):
        raise ValueError("assessment program and run must occur together")
    literal = record["code"]
    if literal is None:
        if (record["source"] is not None or record["rank_certificates"] != {"x": None, "z": None}
                or record["program"] is not None):
            raise ValueError("evidence must be bound to an explicit CSS literal")
        return _summary(status)
    if refusal:
        raise JSONLimitExceeded(refusal[1])
    if type(literal) is not dict or literal.get("kind") != "css":
        raise ValueError("expected a packed positive CSS code literal")
    code = from_dict(literal, max_qubits=limits.max_axis, max_checks=limits.max_axis,
                     max_bits=limits.max_matrix_bits)
    usage["lift_comparison_units"] += comparison_units(lift)
    check_lift(lift, code)
    if presentation_fingerprint(code) != record["source"]:
        raise ValueError("representative CSS fingerprint mismatch")
    k = _rank_dimension(code, record["rank_certificates"], limits, usage)
    if k == 0:
        if record["program"] is not None:
            raise ValueError("no-logicals representatives cannot carry finite distance evidence")
        return _summary("no_logicals", k=0)
    interval = _checked_interval(record, literal, limits, usage) if record["program"] is not None else None
    if k is None or interval is None or record["producer_status"] not in ("exact", "bounded"):
        return _summary(status, k=k)
    degrees = [0] * code.n
    max_weight = 0
    for matrix in (code.hx, code.hz):
        for row in matrix.rows:
            max_weight = max(max_weight, row.bit_count())
            for site in set_bits(row):
                degrees[site] += 1
    return _summary("scored", k, interval,
                    [k, interval["lower_bound"], -max_weight, -max(degrees, default=0)])


def inspect_representative(lift, record, *, limits=AssessmentLimits(), max_lift_comparison_units=1_000_000,
                           include_workflow_inspection=False):
    """Check saved evidence against this exact scalar lift without rerunning its producers.

    A completed workflow must check a finite full CSS interval. A stopped
    prefix, missing proof, or reader refusal yields no objective. Rank uses
    recorded factorization identities and locality uses physical incidences.
    Historical exclusion spend and producer stop explanations are not certified.
    """
    if type(include_workflow_inspection) is not bool:
        raise ValueError("include_workflow_inspection must be boolean")
    usage = _usage()
    if include_workflow_inspection:
        usage["workflow_inspection"] = None
    historical = None
    try:
        refusal = _admit_lift(lift, limits, max_lift_comparison_units)
        _admit_record(record, limits)
        if (type(record) is not dict or set(record) != _FIELDS or record["schema"] != SCHEMA
                or record["representative"] != fingerprint(lift)):
            raise ValueError("invalid checked score schema or representative fingerprint")
        if (type(record["exclusion_steps"]) is not int or record["exclusion_steps"] < 0
                or type(record["stage"]) is not str or not record["stage"]
                or record["reason"] is not None and type(record["reason"]) is not str
                or record["producer_status"] not in ("partial", "budget_exhausted", "exact",
                                                      "bounded", "no_logicals")):
            raise ValueError("invalid producer metadata")
        historical = record["exclusion_steps"]
        checked = _derive(lift, record, limits, refusal, usage)
        if canonical_json(checked) != canonical_json({key: record[key] for key in _SUMMARY}):
            raise ValueError("stored score summary differs from the independently inspected evidence")
        extra = {"workflow_inspection": usage.pop("workflow_inspection")} if include_workflow_inspection else {}
        return {**checked, **extra, "reader_status": "checked", "reason": record["reason"], "stage": record["stage"],
                "reader_usage": usage, "historical_exclusion_steps": historical}
    except JSONLimitExceeded as error:
        status, reason = "budget_exhausted", str(error)
    except (KeyError, TypeError, ValueError) as error:
        status, reason = "invalid_record", str(error)
    usage.pop("workflow_inspection", None)
    return {**_summary(status), "reader_status": status, "stage": "reader", "reason": reason,
            "reader_usage": usage, "historical_exclusion_steps": historical}


def check_historical_policy(lift, score, *, limits, max_lift_comparison_units, reader_usage=None):
    """Check necessary historical feasibility after independent score admission.

    Pass that admission's reader_usage to compare the original inspection
    limits against newly measured charges. The input bounds and evidence have
    already been checked under the caller's policy. The historical limits
    authorize no new enumeration, elimination or proof production here.
    Discarded attempts, wall time and actual past execution remain unverified.
    """
    try:
        _admit_record(score, limits)
        refusal = _admit_lift(lift, limits, max_lift_comparison_units)
        if refusal and (score["code"] is not None or score["exclusion_steps"]):
            raise ValueError(refusal[1])
        check_wire_policy(lift, score, limits, reader_usage)
    except JSONLimitExceeded as error:
        # The caller has admitted the row. A historical policy conflict is an
        # invalid historical record, even if the conflicting field is a cap.
        raise ValueError(f"score exceeds the historical policy: {error}") from error


def evaluate_representative(lift, *, limits=AssessmentLimits(), max_lift_comparison_units=1_000_000):
    """Produce portable evidence and compute a fixed lexicographic objective.

    The assessed packed presentation is checked directly against the supplied
    lift's regular action. A witness-only baseline can support a lower bound
    of one even when stronger exclusion production exhausts its budget.
    """
    refusal = _admit_lift(lift, limits, max_lift_comparison_units)
    record = _record(lift)
    if refusal:
        stage, reason = refusal
        record.update(status="budget_exhausted", producer_status="budget_exhausted",
                      stage=stage, reason=reason)
    else:
        code = lift.lower(max_bits=limits.max_matrix_bits, max_blocks=4, max_sites=limits.max_axis)
        check_lift(lift, code)
        result = assess_css(code, limits=limits)
        literal = to_dict(code)
        literal.pop("name", None)
        record.update(code=literal, source=presentation_fingerprint(code),
                      rank_certificates=result["rank_certificates"], program=result["program"],
                      run=result["run"], exclusion_steps=result["work"]["exclusion_steps"],
                      producer_status=result["status"], stage=result["stage"], reason=result["reason"])
    try:
        _admit_record(record, limits)
        record.update(_derive(lift, record, limits, refusal, _usage()))
        _admit_record(record, limits)
    except JSONLimitExceeded as error:
        record.update(_summary("budget_exhausted"), producer_status="budget_exhausted",
                      stage="record_or_reader", reason=str(error), code=None, source=None,
                      rank_certificates={"x": None, "z": None}, program=None, run=None)
        _admit_record(record, limits)
    return record


__all__ = ["evaluate_representative", "inspect_representative", "check_historical_policy"]
