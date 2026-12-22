"""Small, ordered GF(2) exchange and scalar observations for exactly qldpc 0.5.0.

Only trusted in-process callers may supply live objects. Import is lazy.
No distance, logical-frame or geometry metadata crosses the matrix bridge.
"""

from dataclasses import dataclass, fields
from importlib import metadata
from inspect import getattr_static
from math import inf, isfinite
from numbers import Integral
from time import perf_counter_ns

from qeclang.algebra import BinaryMatrix
from qeclang.analysis.certificates import LogicalWitness, verify_css_logical
from qeclang.codes import CSSCode, same_css_presentation
from qeclang.evidence import digest
from .qldpc import QldpcInteropError, _foreign_arrays, _pack, _subsystem_flag

VERSION = "0.5.0"
METHOD = "brute_force"


class VersionMismatch(QldpcInteropError):
    """The installed distribution or imported module is not the selected release."""


class BudgetExceeded(QldpcInteropError):
    """An admission bound would be exceeded."""


def dependencies():
    try:
        installed = metadata.version("qldpc")
    except metadata.PackageNotFoundError as exc:
        raise ImportError(f"missing qldpc=={VERSION}") from exc
    if installed != VERSION:
        raise VersionMismatch(f"expected qldpc=={VERSION}, found {installed}")
    import qldpc
    import numpy
    import galois

    if qldpc.__version__ != installed:
        raise VersionMismatch("loaded qldpc differs from installed distribution")
    return qldpc, numpy, galois


@dataclass(frozen=True)
class Limits:
    max_axis: int = 64
    max_elements: int = 1_000_000
    max_bytes: int = 8_000_000
    max_candidates: int = 65_536

    def __post_init__(self):
        for f in fields(self):
            value = getattr(self, f.name)
            if type(value) is not int or not 0 <= value <= f.default:
                raise ValueError(f"invalid {f.name}")

    def shape(self, mx, mz, n, itemsize=1):
        elements = (mx + mz) * n + mx * mz
        if n > 18 or max(mx, mz, n) > self.max_axis:
            raise BudgetExceeded("axis limit")
        if elements > self.max_elements or elements * itemsize > self.max_bytes:
            raise BudgetExceeded("matrix element or byte limit")
        return elements


def packed(code):
    return dict(n=code.n, hx=list(code.hx.rows), hz=list(code.hz.rows))


def _shape(code, limits):
    if type(code) is not CSSCode or any(type(h) is not BinaryMatrix for h in (code.hx, code.hz)):
        raise QldpcInteropError("expected packed positive CSSCode")
    return limits.shape(code.hx.nrows, code.hz.nrows, code.n)


def plan(code, limits=Limits()):
    """Reserve nonzero logical cosets times stabilizer combinations per sector."""
    elements = _shape(code, limits)
    ranks = dict(x=code.hx.rank(), z=code.hz.rank())
    k = code.n - sum(ranks.values())
    candidates = {s: ((1 << k) - 1) << rank for s, rank in ranks.items()}
    if max(candidates.values()) > limits.max_candidates:
        raise BudgetExceeded("sector candidate limit")
    return dict(n=code.n, rank=ranks, k=k, elements=elements, candidates=candidates)


def _binary(array):
    # Copy in the original integer dtype. In particular 256 must not become uint8 zero.
    owned = array.copy()
    if any(value != 0 and value != 1 for value in owned.flat):
        raise QldpcInteropError("nonbinary GF(2) buffer")
    return _pack(owned)


def from_qldpc(external, *, limits=Limits()):
    """Take an owned snapshot. Callers must exclude writers during live-object access."""
    return _import_checks(external, limits, dependencies())


def _import_checks(external, limits, deps):
    q, np, gf = deps
    if not isinstance(external, q.codes.CSSCode):
        raise QldpcInteropError("expected qldpc CSSCode")
    # Reuse only the version-independent presentation checks, never the old loader.
    for field in (
        "sign",
        "phase",
        "sign_x",
        "sign_z",
        "phase_x",
        "phase_z",
        "_sign",
        "_phase",
        "_sign_x",
        "_sign_z",
        "_phase_x",
        "_phase_z",
        "gauge_ops",
        "_gauge_dimension",
    ):
        if getattr_static(external, field, None) is not None:
            raise QldpcInteropError("unsupported sign, phase or gauge extension")
    # The legacy helper only obtains views. Apply this release's typed
    # admission checks once, before any copy, cast or subsystem arithmetic.
    x, z = _foreign_arrays(external, q, np, gf, inf, inf)
    limits.shape(len(x), len(z), x.shape[1], max(x.itemsize, z.itemsize))
    try:
        code = CSSCode(_binary(x), _binary(z))
    except QldpcInteropError:
        raise
    except ValueError as error:
        raise QldpcInteropError("noncommuting CSS checks") from error
    _subsystem_flag(external)
    return code


def to_qldpc(code, *, limits=Limits()):
    _shape(code, limits)
    foreign, _ = _export_checks(code, limits, dependencies())
    return foreign


def _export_checks(code, limits, deps):
    q, np, _ = deps
    arrays = []
    for matrix in (code.hx, code.hz):
        data = np.zeros(matrix.shape, dtype=np.uint8)
        for i, row in enumerate(matrix.rows):
            for j in range(code.n):
                data[i, j] = (row >> j) & 1
        arrays.append(data)
    foreign = q.codes.CSSCode(*arrays, field=2)
    retained = _import_checks(foreign, limits, deps)
    if type(foreign) is not q.codes.CSSCode or not same_css_presentation(code, retained):
        raise QldpcInteropError("changed ordered CSS presentation")
    return foreign, retained


_UNOBSERVED = object()
_EXACT_METHODS = (METHOD, "brouwer_zimmermann", "connected_cluster")


def _scalar(value, n, k, sentinel, metric="css"):
    if value is sentinel:
        if metric == "fault":
            return None, "no_undetected_flip_in_model"
        if k == 0:
            return None, "no_logicals"
        raise ValueError("unexpected NO_DISTANCE")
    if isinstance(value, float) and not isfinite(value):
        raise ValueError("nonfinite distance")
    if (
        metric != "css"
        or not k
        or isinstance(value, bool)
        or not isinstance(value, Integral)
        or not 1 <= value <= n
    ):
        raise ValueError("invalid CSS distance")
    return int(value), None


def classify(
    code,
    value,
    *,
    method,
    cutoff,
    known,
    generic,
    entry=None,
    trials=None,
    known_bound=_UNOBSERVED,
    actual_trials=None,
    metric="css",
):
    """Describe a caller-observed call. Only an identified exact entry can claim exactness.

    Supply the *pre-call* exact value and, for bounds, the separately observed
    prior upper bound. Explicit None means the bound cache was checked and empty.
    """
    if type(generic) is not bool or type(method) is not str:
        raise ValueError("invalid method or class")
    if metric not in ("css", "fault") or entry not in (None, "exact", "bound"):
        raise ValueError("unsupported metric or entry")
    if type(cutoff) is not int or cutoff < 0:
        raise ValueError("invalid cutoff")
    for count in (trials, actual_trials):
        if count is not None and (type(count) is not int or count < 0):
            raise ValueError("invalid trial count")
    # Preserve unambiguous exact-only method names. 'auto' belongs to both APIs.
    if entry is None:
        entry = "exact" if method in _EXACT_METHODS and trials is None else "unknown"
    if entry == "exact" and trials is not None:
        raise ValueError("trial count on an exact call")
    if entry != "bound" and (actual_trials is not None or known_bound is not _UNOBSERVED):
        raise ValueError("observed trial and bound metadata require entry='bound'")
    q, _, _ = dependencies()
    k = plan(code)["k"]
    sentinel = q.codes.NO_DISTANCE
    normalized, kind = _scalar(value, code.n, k, sentinel, metric)
    if known is not None:
        prior, _ = _scalar(known, code.n, k, sentinel, metric)
        if prior != normalized:
            raise ValueError("known distance disagrees with return value")
        known = "NO_DISTANCE" if known is sentinel else prior

    hit = True if known is not None else None
    if entry == "bound":
        initial = code.n
        if known_bound is not _UNOBSERVED:
            if known_bound is not None:
                known_bound, _ = _scalar(known_bound, code.n, k, sentinel)
                if known_bound is None or normalized is None or normalized > known_bound:
                    raise ValueError("inconsistent prior bound")
                initial = known_bound
        # qldpc can return before selecting a backend, including on None trials.
        reuse = known_bound is not _UNOBSERVED and known_bound is not None and trials is None
        stopped = known is not None or reuse or trials == 0 or cutoff >= initial
        if known is None and known_bound is not _UNOBSERVED:
            # A new trial can tie a previous bound. Equality alone cannot
            # establish that the old value supplied the result.
            if known_bound is None or normalized != known_bound:
                hit = False
            elif stopped:
                hit = True
        if stopped:
            if actual_trials not in (None, 0):
                raise ValueError("trials reported for an early return")
            if known is None and known_bound is not _UNOBSERVED and normalized != initial:
                raise ValueError("inconsistent early return")
            actual_trials = 0
        elif actual_trials is not None and actual_trials > (1 if trials is None else trials):
            raise ValueError("trials exceed request")
    elif entry == "exact" and generic:
        hit = known is not None

    if kind is None:
        if hit or not generic:
            kind = "unverified_hint"
        elif entry == "exact" and method in (*_EXACT_METHODS, "auto"):
            kind = "producer_upper" if cutoff > 1 and normalized <= cutoff else "producer_exact"
        elif entry == "bound" and method in ("decoder", "auto") and hit is False and actual_trials:
            kind = "producer_upper"
        else:
            kind = "estimate"
    resolved = (
        method if method != "auto" and kind in ("producer_exact", "producer_upper") else "unknown"
    )
    return dict(
        value=normalized,
        return_type=type(value).__name__,
        entry=entry,
        method=method,
        resolved=resolved,
        metric=metric,
        cutoff=cutoff,
        known=known,
        known_bound="unknown" if known_bound is _UNOBSERVED else known_bound,
        cache_hit=hit,
        requested_trials=trials,
        actual_trials=actual_trials,
        guarantee=kind,
    )


def _candidate(foreign, code, k, deps):
    """Check one paired candidate, without claiming a logical frame or a minimum."""
    _, np, gf = deps
    words = []
    for s in "XZ":
        array = foreign.get_logical_ops(s)
        if type(array) is not gf.GF2 or array.shape != (k, code.n) or array.dtype.kind not in "iu":
            raise QldpcInteropError("invalid logical array")
        words.append(_binary(array[:1].view(np.ndarray)).rows[0])
    return dict(x=words[0], z=words[1])


def check_candidate(code, pair):
    if (
        type(pair) is not dict
        or pair.keys() != {"x", "z"}
        or any(type(v) is not int for v in pair.values())
    ):
        raise QldpcInteropError("missing logical pair")
    x, z = pair["x"], pair["z"]
    if not verify_css_logical(code, LogicalWitness("x", x, z, x.bit_count())):
        raise QldpcInteropError("invalid logical pair")


def observe(code, sector, *, limits=Limits()):
    """One requested sector on a fresh base class. No retries, auto or family shortcuts."""
    if sector not in ("x", "z"):
        raise ValueError("explicit x or z required")
    budget = plan(code, limits)
    deps = dependencies()
    foreign, retained = _export_checks(code, limits, deps)
    q, _, _ = deps
    ranks = {"x": int(foreign.code_x.rank), "z": int(foreign.code_z.rank)}
    k = int(foreign.dimension)
    if ranks != budget["rank"] or k != budget["k"] or len(foreign) != code.n:
        raise QldpcInteropError("rank or dimension disagreement")
    pauli = sector.upper()
    before = foreign.get_distance_if_known(pauli)
    if k and before is not None:
        raise QldpcInteropError("unexpected precomputed distance (unverified hint)")
    if not k and before is not q.codes.NO_DISTANCE:
        raise QldpcInteropError("missing k=0 sentinel")
    start = perf_counter_ns()
    raw = foreign.get_distance_exact(pauli, method=METHOD, cutoff=0)
    elapsed = perf_counter_ns() - start
    value, kind = _scalar(raw, code.n, k, q.codes.NO_DISTANCE)
    if kind is None:
        # The fresh generic exact call above has no prior value or early exit.
        kind = "producer_exact"
    after = foreign.get_distance_if_known(pauli)
    if (not k and after is not q.codes.NO_DISTANCE) or (k and after != value):
        raise QldpcInteropError("unexpected cache state after search")
    pair = None
    if k:
        pair = _candidate(foreign, code, k, deps)
        check_candidate(code, pair)
    return dict(
        source=digest(packed(code)),
        retained=packed(retained),
        version=VERSION,
        sector=sector,
        object_type=type(foreign).__name__,
        method=METHOD,
        resolved=METHOD if k else "known_no_logicals",
        cutoff=0,
        before=None if k else "NO_DISTANCE",
        after=value if k else "NO_DISTANCE",
        return_type=type(raw).__name__,
        value=value,
        guarantee=kind,
        elapsed_ns=elapsed,
        rank=ranks,
        k=k,
        pair=pair,
    )
