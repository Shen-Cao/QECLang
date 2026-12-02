"""Lower a checked, nontrivial cyclic quotient representative to native CSS evidence."""
from ..lifted_witness import export_admitted_pair, native_envelope


def to_native_cyclic_witness(lift, record, *, code=None, limits=None, max_axis=4096,
                             max_matrix_bits=8_000_000, max_word_bits=100_000, max_lift_comparison_units=1_000_000):
    from . import CyclicQuotientLimits
    from .logical_check import _FIELDS, check_cyclic_logical
    limits = CyclicQuotientLimits() if limits is None else limits
    if not isinstance(limits, CyclicQuotientLimits):
        raise TypeError("expected CyclicQuotientLimits")
    out = native_envelope("qeclang.cyclic_quotient_logical_native.v1", code, max_axis=max_axis,
                          max_matrix_bits=max_matrix_bits, max_word_bits=max_word_bits,
                          max_lift_comparison_units=max_lift_comparison_units)
    if type(record) is dict and len(record) in (len(_FIELDS), len(_FIELDS)+1):
        primary, dual = record.get("operator"), record.get("dual")
        if type(primary) is list and (dual is None or type(dual) is list):
            count = len(primary) + (len(dual) if dual is not None else 0)
            if count <= limits.max_input_sites:
                cap = limits.max_input_sites
                record = {**record, "operator": primary[:cap+1], "dual": None if dual is None else dual[:cap+1]}
    review = check_cyclic_logical(lift, record, limits=limits)
    out["sparse_verification_steps"] = review["steps"]
    if review["status"] != "checked":
        return {**out, "status": review["status"], "reason": review["reason"]}
    if review["kind"] == "zero_class":
        return {**out, "status": "zero_class", "reason": "the zero class has no odd-pairing witness"}
    return export_admitted_pair(lift, code, review["source"], review["sector"], record["operator"], record["dual"],
                                review["weight"], out)
