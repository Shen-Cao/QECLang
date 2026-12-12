"""Choose a projection or an exact chain decoder under explicit limits."""
from qeclang.decoding.walsh import WalshLimitExceeded
from .product import decode_simplex_product
from .trellis import _valid_limits, decode_simplex_trellis


def decode_simplex(m, syndrome, length=None, *, method="projection", max_sites=1_000_000,
                   max_states=1_000_000, max_work=100_000_000, max_bits=64_000_000,
                   max_count_bits=4096):
    """Run one method or refine an incomplete projection with a trellis.

    In auto mode the initial projection must be admitted. If it already
    determines weight and multiplicity it is returned directly. Otherwise
    only the residual work budget is available to the exact refinement.
    No partial trellis state is used after a quota failure.
    """
    if type(method) is not str or method not in ("projection", "trellis", "auto"):
        raise ValueError("expected projection, trellis or auto")
    _valid_limits(max_sites, max_states, max_work, max_bits, max_count_bits)
    shape = dict(max_sites=max_sites, max_states=max_states)
    payload = dict(max_bits=max_bits, max_count_bits=max_count_bits)
    if method == "trellis":
        return decode_simplex_trellis(m, syndrome, length, max_work=max_work, **shape, **payload)
    estimate = decode_simplex_product(m, syndrome, length, max_work=max_work, **shape)
    if method == "projection":
        return estimate
    if estimate["multiplicity"] is not None:
        return {**estimate, "trellis_status": "unneeded"}
    work = estimate["walsh_work"]
    try:
        exact = decode_simplex_trellis(m, syndrome, length, max_work=max_work-work, **shape, **payload)
    except WalshLimitExceeded as exc:
        return {**estimate, "trellis_status": "budget_exhausted", "trellis_reason": str(exc)}
    if not estimate["lower_bound"] <= exact["minimum_weight"] <= estimate["upper_bound"]:
        raise ArithmeticError("trellis minimum contradicts projection bounds")
    return {**exact, "trellis_status": "completed", "projection_work": work}
