"""Portable observations and paired logical candidates from the pinned CSS adapter."""

from importlib.metadata import version
from platform import python_version
from time import monotonic

from qeclang.algebra import BinaryMatrix
from qeclang.codes import CSSCode
from qeclang.evidence import digest, inspect, make_request, produce
from qeclang.evidence.protocol import (
    ASSUMPTIONS,
    FAILURES,
    MAX_WORK,
    PARTIAL,
    RECORD,
    admit,
    fields,
    integer,
    label,
    require,
    sectors,
    validate_css,
)
from qeclang.evidence.scalar_gb import expand_gb, verify_gb
from . import qldpc_050 as bridge

SCHEMA = "qeclang.qldpc.candidates.v1"
LITERAL = "qeclang.ordered-css.v1"
LOGICAL = "get_logical_ops"
STAGES = ("S0", "S1", "S2")


def ordered_css(css, *, source):
    """Host pin for a literal positive binary CSS presentation."""
    data = admit(dict(schema=LITERAL, source=source, css=css))
    label(data["source"])
    validate_css(data["css"])
    return data


def _input(pin, expansion):
    require(type(pin) is dict, "expected host input")
    if pin.get("schema") == LITERAL:
        fields(pin, ("schema", "css", "source"))
        label(pin["source"])
        require(expansion is None, "unexpected expansion")
        css = pin["css"]
    else:
        require(type(expansion) is dict, "missing expansion")
        css = verify_gb(pin, expansion)
    validate_css(css)
    return css


def _requests(pin, css, stage):
    require(type(stage) is str and stage in STAGES, "unknown stage")
    source = digest(pin)
    requests = {
        s: make_request(css, source=source, node="scalar_" + s, sector=s, through=0, candidates=0)
        for s in ("xz" if stage == "S2" else "x")
    }
    if stage != "S0":
        requests["pair"] = make_request(
            css,
            source=source,
            node="pair",
            sector="both" if stage == "S2" else "x",
            through=0,
            candidates=0,
            required=["rank", "relation", "upper"],
        )
    if stage == "S2":
        requests["local"] = make_request(css, source=source, node="local", through=min(2, css["n"]))
    return requests


def _logical_rows(array, k, n, deps):
    # One recomputation gives both halves in a single frame. Check zeros in
    # the opposite physical half before projecting to pure CSS operators.
    _, np, gf = deps
    require(
        type(array) is gf.GF2 and array.shape == (2 * k, 2 * n) and array.dtype.kind in "iu",
        "invalid logical array",
    )
    rows = array.view(np.ndarray).copy()
    require(all(v == 0 or v == 1 for v in rows.flat), "nonbinary logical operator")
    require(not rows[:k, n:].any() and not rows[k:, :n].any(), "mixed logical operators")
    return {
        s: [sum(int(v) << i for i, v in enumerate(row)) for row in block]
        for s, block in (("x", rows[:k, :n]), ("z", rows[k:, n:]))
    }


class _ReleaseMismatch(Exception):
    """A nonempty release label explicitly contradicts the selected version."""


def _check_release(value):
    label(value)
    if value != bridge.VERSION:
        raise _ReleaseMismatch


def _foreign(q, code, budget, environment, deps, tick):
    tick()
    _check_release(version("qldpc"))
    tick()
    obj = bridge.to_qldpc(code)
    tick()
    origin = digest(q)
    k = budget["k"]
    proofs, claims = {}, {}
    if q["node"] == "pair":
        method = LOGICAL
        tick()
        raw = obj.get_logical_ops(recompute=True)
        tick()
        rows = _logical_rows(raw, k, code.n, deps)
        indices = {}
        for s in sectors(q):
            other = "z" if s == "x" else "x"
            i = min(range(k), key=lambda j: rows[s][j].bit_count())
            indices[s] = i
            word = rows[s][i]
            proofs[s] = dict(
                origin=origin,
                sector=s,
                word=word,
                dual=rows[other][i],
                weight=word.bit_count(),
                layers=[],
            )
        call = dict(
            recompute=True, field="GF(2)", shape=list(raw.shape), rows=rows, selected=indices
        )
    else:
        method = bridge.METHOD
        s = q["sector"]
        pauli = s.upper()
        tick()
        before = obj.get_distance_if_known(pauli)
        require(before is None, "unexpected precomputed distance")
        tick()
        value = obj.get_distance_exact(pauli, method=method, cutoff=0)
        tick()
        after = obj.get_distance_if_known(pauli)
        require(type(value) is int and 1 <= value <= code.n and after == value, "bad scalar")
        call = dict(
            entry="get_distance_exact",
            before=before,
            after=after,
            return_type="int",
            candidates=budget["candidates"][s],
        )
        claims[s] = dict(exact=value, lower=value, upper=value)
    tick()
    _check_release(version("qldpc"))
    tick()
    retained = bridge.from_qldpc(obj)
    tick()
    target = bridge.packed(retained)
    require(target == q["input"], "changed ordered checks")
    artifact = dict(origin=origin, target=target, permutation=q["permutation"], proofs=proofs)
    record = dict(
        schema=RECORD,
        request=origin,
        status="completed",
        assumptions=list(ASSUMPTIONS),
        producer=dict(
            name="qldpc",
            version=bridge.VERSION,
            method=method,
            environment=environment["python"],
            cutoff=0,
            cache=False,
        ),
        artifact=artifact,
        edge=[q["expected"], digest(artifact)],
        reported=claims,
        assurance="observed" if proofs else "producer_computed",
    )
    return dict(request=q, call=call, record=record)


def export_candidates(source, *, stage, timeout_ms=60000):
    """Make a single in-process attempt. The deadline is cooperative, not a process kill."""
    timeout_ms = integer(timeout_ms, "timeout_ms", maximum=60000)
    deadline = monotonic() + timeout_ms / 1000
    pin = admit(source)
    require(type(pin) is dict, "expected host input")
    expansion = None if pin.get("schema") == LITERAL else expand_gb(pin)
    css = _input(pin, expansion)
    requests = _requests(pin, css, stage)
    base = dict(schema=SCHEMA, stage=stage, source=pin, expansion=expansion, timeout_ms=timeout_ms)

    def tick():
        if monotonic() >= deadline:
            raise TimeoutError

    try:
        tick()
        try:
            code = CSSCode(*(BinaryMatrix(css[key], css["n"]) for key in ("hx", "hz")))
        except ValueError:
            tick()
            return base | dict(status="invalid_input")
        tick()
        budget = bridge.plan(code)
        tick()
        if not budget["k"]:
            return base | dict(status="unsupported")
        environment = {"qldpc": version("qldpc")}
        _check_release(environment["qldpc"])
        tick()
        import qldpc

        _check_release(qldpc.__version__)
        tick()
        deps = bridge.dependencies()
        for name in ("numpy", "galois", "numba"):
            tick()
            environment[name] = version(name)
            label(environment[name])
        tick()
        environment["python"] = python_version()
        label(environment["python"])
        nodes = {}
        for name, q in requests.items():
            tick()
            if name == "local":
                record = produce(q)
                tick()
                if record["status"] != "completed":
                    return base | dict(status=record["status"])
                nodes[name] = dict(request=q, record=record)
            else:
                nodes[name] = _foreign(q, code, budget, environment, deps, tick)
        tick()
        data = admit(base | dict(status="completed", nodes=nodes, environment=environment))
        tick()
        return data
    except TimeoutError:
        status = "timeout"
    except bridge.BudgetExceeded:
        status = "budget_exhausted"
    except _ReleaseMismatch:
        status = "version_mismatch"
    except bridge.VersionMismatch:
        # The bridge also rejects unreadable metadata (e.g. version() returned
        # None). After our positive check its exception alone proves no version.
        status = "backend_error"
    except ImportError as error:
        # PackageNotFoundError is a ModuleNotFoundError. The bridge wraps it
        # as an explicit cause. An unreadable extension can raise plain ImportError.
        missing = isinstance(error, ModuleNotFoundError) or isinstance(
            error.__cause__, ModuleNotFoundError
        )
        status = "dependency_missing" if missing else "backend_error"
    except (
        OSError,
        TypeError,
        ValueError,
        ArithmeticError,
        LookupError,
        RuntimeError,
        AttributeError,
    ):
        status = "backend_error"
    return base | dict(status="timeout" if monotonic() >= deadline else status)


def _check_pair(q, call, r, k):
    fields(call, ("recompute", "field", "shape", "rows", "selected"))
    n = q["input"]["n"]
    require(
        call["recompute"] is True
        and call["field"] == "GF(2)"
        and digest(call["shape"]) == digest([2 * k, 2 * n]),
        "wrong logical layout",
    )
    rows = call["rows"]
    fields(rows, "xz")
    for words in rows.values():
        require(type(words) is list and len(words) == k, "wrong logical row count")
        for word in words:
            integer(word, "logical", maximum=(1 << n) - 1)
    fields(call["selected"], sectors(q))
    require(not r["reported"] and r["assurance"] == "observed", "unexpected pair claim")
    for s, index in call["selected"].items():
        i = integer(index, "logical index", maximum=k - 1)
        p = r["artifact"]["proofs"][s]
        other = "x" if s == "z" else "z"
        require(p["word"] == rows[s][i] and p["dual"] == rows[other][i], "wrong pair binding")


def _check_node(name, q, node, facts, env):
    r = node["record"]
    meta = r["producer"]
    require(meta["cache"] is False and meta["environment"] == env["python"], "cache or runtime")
    if name == "local":
        require(
            meta["name"] == "qeclang.reference"
            and meta["version"] == "1"
            and meta["method"] == "span/support"
            and r["assurance"] == "producer_computed",
            "wrong reference node",
        )
        return
    require(meta["name"] == "qldpc" and meta["version"] == bridge.VERSION, "wrong release")
    call = node["call"]
    if name == "pair":
        require(meta["method"] == LOGICAL, "wrong candidate method")
        _check_pair(q, call, r, facts["k"])
        return
    require(
        meta["method"] == bridge.METHOD
        and r["assurance"] == "producer_computed"
        and not r["artifact"]["proofs"],
        "unexpected scalar evidence",
    )
    fields(r["reported"], [name])
    claim = r["reported"][name]
    value = integer(claim["exact"], "scalar", maximum=q["input"]["n"])
    require(value and value == claim["lower"] == claim["upper"], "invalid scalar")
    counts = ((1 << facts["k"]) - 1) << facts["rank"][name]
    expected = dict(
        entry="get_distance_exact", before=None, after=value, return_type="int", candidates=counts
    )
    require(digest(call) == digest(expected), "foreign scalar binding")
    return value


def _merge(stage, verified):
    """Intersect checked intervals only. A missing exclusion drops that lower endpoint."""
    if stage == "S0":
        return {}
    if stage == "S1":
        return {"x": verified["pair"]["x"]}
    result = {}
    for s in ("x", "z", "full"):
        local = verified["local"].get(s, {})
        upper = verified["pair"][s]["upper"]
        bound = result[s] = dict(upper=min(upper, local.get("upper", upper)))
        if "lower" in local:
            lower = bound["lower"] = local["lower"]
            require(lower <= bound["upper"], "incompatible verified bounds")
            if lower == bound["upper"]:
                bound["exact"] = lower
    return result


def read_candidates(bundle, *, source, stage, max_work=MAX_WORK):
    """Check against an independent pin. Never execute a constructor or external backend."""
    result = dict(status="verification_failed", predicates={}, reported={}, checks={})
    try:
        remaining = integer(max_work, "max_work", maximum=MAX_WORK)
        pin, data = admit(source), admit(bundle)
        common = ("schema", "stage", "source", "expansion", "timeout_ms", "status")
        require(type(data) is dict, "expected package")
        success = data.get("status") == "completed"
        fields(data, (*common, "nodes", "environment") if success else common)
        require(
            data["schema"] == SCHEMA
            and stage == data["stage"]
            and digest(pin) == digest(data["source"]),
            "wrong profile or source",
        )
        css = _input(pin, data["expansion"])
        requests = _requests(pin, css, stage)
        timeout = integer(data["timeout_ms"], "timeout_ms", maximum=60000)
        if not success:
            require(data["status"] in (*FAILURES, *PARTIAL), "unknown failure")
            return result | dict(status=data["status"])
        require(timeout > 0, "zero execution budget")
        env = data["environment"]
        fields(env, ("python", "qldpc", "galois", "numpy", "numba"))
        for value in env.values():
            label(value)
        require(env["qldpc"] == bridge.VERSION, "wrong package version")
        fields(data["nodes"], requests)
        verified, checks, reported = {}, {}, {}
        for name, q in requests.items():
            node = data["nodes"][name]
            fields(
                node, ("request", "record") if name == "local" else ("request", "record", "call")
            )
            require(digest(node["request"]) == digest(q), "wrong host request")
            require(
                type(node["record"]) is dict and node["record"].get("status") == "completed",
                "incomplete node",
            )
            report = inspect(q, node["record"], max_work=remaining)
            if report["status"] == "budget_exhausted":
                return result | dict(status="budget_exhausted")
            require(report["status"] in ("checked", "partial"), report.get("reason", "bad node"))
            facts = {p["predicate"]: p["value"] for p in report["predicates"]}
            require(facts["k"] > 0, "finite distance requires logicals")
            value = _check_node(name, q, node, facts, env)
            if value is not None:
                reported[name] = value
            checks[name] = report
            verified[name] = facts
            # Only the last (reference) node can enumerate any nonzero layers.
            remaining -= 1
        bounds = _merge(stage, verified)
        conflicts = [
            s
            for s, v in reported.items()
            if s in bounds and not bounds[s].get("lower", 1) <= v <= bounds[s]["upper"]
        ]
        result.update(bundle=digest(data), checks=checks, reported=reported, conflicts=conflicts)
        if conflicts:
            return result | dict(status="quarantined", independent_bounds=bounds)
        status = "observed" if stage == "S0" else checks["pair"]["status"]
        if stage == "S2":
            status = checks["local"]["status"]
        return result | dict(status=status, predicates=bounds)
    except (TypeError, ValueError) as error:
        return result | dict(reason=str(error))
