"""Bounded native export of a checked sparse logical pair on a scalar lift."""
from qeclang.codes import CSSCode
from qeclang.constructions.records import fingerprint
from .certificate_io import certificate_record, verify_certificate_record
from .certificates import LogicalWitness


def native_envelope(schema, code, *, max_axis, max_matrix_bits, max_word_bits, max_lift_comparison_units):
    budgets = dict(max_axis=max_axis, max_matrix_bits=max_matrix_bits, max_word_bits=max_word_bits,
                   max_lift_comparison_units=max_lift_comparison_units)
    if any(type(v) is not int or not 0 <= v < 2**63 for v in budgets.values()):
        raise ValueError("native admission limits must be nonnegative bounded integers")
    if code is not None and not isinstance(code, CSSCode):
        raise TypeError("native witness conversion requires a packed CSSCode")
    return dict(schema=schema, status=None, reason=None, source=None, presentation=None,
                certificate=None, comparison_units=0, limits=budgets)


def _pack(sites, n):
    word, previous = 0, -1
    for site in sites:
        if type(site) is not int or not previous < site < n:
            raise ValueError("native witness sites must be sorted, distinct and in range")
        word |= 1 << site
        previous = site
    return word


def export_admitted_pair(lift, code, source, sector, operator, dual, weight, out):
    """Pack only after both sparse facts and the explicit physical costs were admitted."""
    from qeclang.workflow.lift_relations import check_lift, comparison_units
    budget = out["limits"]
    n = lift.n
    mx, mz = lift.check_counts
    required = dict(max_axis=max(n, mx, mz), max_matrix_bits=(mx+mz)*n+mx*mz,
                    max_word_bits=2*n, max_lift_comparison_units=comparison_units(lift))
    for key, cost in required.items():
        if cost > budget[key]:
            return {**out, "status": "budget_exhausted", "reason": f"native witness conversion exceeds {key}"}
    if code is None:
        code = lift.lower(max_sites=budget["max_axis"], max_blocks=4, max_bits=budget["max_matrix_bits"])
    try:
        out["comparison_units"] = required["max_lift_comparison_units"]
        if fingerprint(lift) != source:
            raise ValueError("sparse witness belongs to a different construction")
        check_lift(lift, code)
        physical = LogicalWitness(sector, _pack(operator, n), _pack(dual, n), weight)
        certificate = certificate_record(code, physical)
        if not verify_certificate_record(code, certificate, max_axis=budget["max_axis"], max_bits=budget["max_word_bits"]):
            raise ValueError("native CSS witness failed independent verification")
    except ValueError as error:
        return {**out, "status": "invalid_record", "reason": str(error)}
    return {**out, "status": "checked", "source": source, "presentation": certificate["source"],
            "certificate": certificate}
