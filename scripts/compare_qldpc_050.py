"""Isolated qldpc 0.5.0 comparison on the fixed 14 presentations and four constructors."""

import argparse
from dataclasses import asdict
from importlib import metadata
import json
import os
from pathlib import Path
import selectors
import subprocess
import sys
from time import monotonic, perf_counter_ns

from qeclang.algebra import BinaryMatrix
from qeclang.analysis import css_distance
from qeclang.analysis.certificates import certify_css_logical, verify_css_logical
from qeclang.catalog.references import build_reference, reference_cases
from qeclang.codes import CSSCode, same_css_presentation
from qeclang.evidence import canonical_bytes, digest
from qeclang.evidence.protocol import admit, fields, integer, require
from qeclang.interop import qldpc_050 as adapter
from qeclang.transforms import permute_qubits
from qeclang.workflow.row_equivalence import row_maps, verify_row_equivalence

SCHEMA = "qeclang.qldpc050.comparison.v1"
FAMILIES = ("steane", "hgp_open_2_3", "toric_2", "bicycle_cyclic_3")
CASES = {case.id: case for case in reference_cases() if case.expected_n <= 18}
CAP = 65536
NATIVE_CAP = 100000
MAX_TIMEOUT_MS = 300000
MAX_MAP_BITS = 1_000_000


def _direct(code, s):
    """Direct control with its own unpacking, raw call and ordered readback."""
    import numpy as np
    from qldpc import codes

    arrays = []
    for m in (code.hx, code.hz):
        a = np.asarray([[row >> i & 1 for i in range(code.n)] for row in m.rows], dtype=np.uint8)
        arrays.append(a.reshape(m.shape))
    foreign = codes.CSSCode(*arrays, field=2)
    retained = {"n": len(foreign)}
    for key, matrix, expected in zip(
        ("hx", "hz"), (foreign.matrix_x, foreign.matrix_z), (code.hx, code.hz)
    ):
        require(matrix.shape == expected.shape, "direct shape changed")
        rows = matrix.view(np.ndarray).tolist()
        require(all(v in (0, 1) for row in rows for v in row), "nonbinary direct result")
        retained[key] = [sum(v << j for j, v in enumerate(row)) for row in rows]
        require(retained[key] == list(expected.rows), "direct ordering changed")
    rank = dict(x=int(foreign.code_x.rank), z=int(foreign.code_z.rank))
    k = int(foreign.dimension)
    require(k == code.k and rank == dict(x=code.hx.rank(), z=code.hz.rank()), "direct ranks")
    known = foreign.get_distance_if_known(s.upper())
    require(known is (None if k else codes.NO_DISTANCE), "direct cache")
    raw = foreign.get_distance_exact(s.upper(), method="brute_force", cutoff=0)
    if k:
        require(type(raw) is int and 1 <= raw <= code.n, "direct scalar")
    else:
        require(raw is codes.NO_DISTANCE, "direct k=0 sentinel")
    return dict(
        rank=rank,
        k=k,
        value=raw if k else None,
        return_type=type(raw).__name__,
        retained=retained,
        sector=s,
        method="brute_force",
        cutoff=0,
        before=None if k else "NO_DISTANCE",
    )


def _family(name):
    from qldpc import codes

    if name == "steane":
        return codes.SteaneCode()
    if name == "hgp_open_2_3":
        return codes.HGPCode(codes.RepetitionCode(2), codes.RepetitionCode(3), set_logicals=False)
    if name == "toric_2":
        return codes.ToricCode(2, rotated=False)
    require(name == "bicycle_cyclic_3", "unknown constructor")
    from sympy.abc import x, y

    return codes.BBCode({x: 3, y: 1}, 1 + x, 1 + x**2 * y)


def _run_pair(code, limits):
    values = {}
    timing = {"direct": [], "adapter": []}
    for trial in range(6):
        for key in ("direct", "adapter") if trial % 2 == 0 else ("adapter", "direct"):
            start = perf_counter_ns()
            observation = {
                s: (
                    _direct(code, s) if key == "direct" else adapter.observe(code, s, limits=limits)
                )
                for s in "xz"
            }
            timing[key].append(perf_counter_ns() - start)
            if not trial:
                values[key] = observation
            else:
                for s, item in observation.items():
                    previous = values[key][s]
                    require(
                        all(item[k] == v for k, v in previous.items() if k != "elapsed_ns"),
                        "inconsistent repeat",
                    )
    return dict(**values, timing_ns=timing)


def _build(name, limits):
    require(type(name) is str and name in CASES, "unknown case")
    case = CASES[name]
    limits.shape(case.x_checks, case.z_checks, case.expected_n)
    return build_reference(name, max_qubits=18)


def _task(request):
    fields(request, ("case", "kind", "limits", "source"))
    name = request["case"]
    require(
        type(name) is str
        and name in CASES
        and (request["kind"] == "same" or (request["kind"] == "family" and name in FAMILIES)),
        "unknown task",
    )
    fields(request["limits"], asdict(adapter.Limits()))
    limits = adapter.Limits(**request["limits"])
    code = _build(name, limits)
    budget = adapter.plan(code, limits)
    require(request["source"] == digest(adapter.packed(code)), "wrong source")
    return code, limits, budget


class InvalidRequest(ValueError):
    """Worker admission failed before optional imports or execution."""


def worker(request):
    try:
        request = admit(request)
        code, limits, _ = _task(request)
    except adapter.BudgetExceeded:
        raise
    except (TypeError, ValueError) as exc:
        raise InvalidRequest from exc
    adapter.dependencies()
    versions = {name: metadata.version(name) for name in ("qldpc", "numpy", "galois", "numba")}
    if request["kind"] == "family":
        ext = _family(request["case"])
        imported = adapter.from_qldpc(ext, limits=limits)
        # Compare the adapter to the retained raw matrices without reusing its packing.
        for a, m in zip((ext.matrix_x, ext.matrix_z), (imported.hx, imported.hz)):
            require(
                a.shape == m.shape
                and all(
                    int(a[i, j]) == (word >> j & 1)
                    for i, word in enumerate(m.rows)
                    for j in range(m.ncols)
                ),
                "family import changed",
            )
        result = dict(target=adapter.packed(imported), constructor=type(ext).__name__)
    else:
        result = _run_pair(code, limits)
    return dict(status="completed", request=digest(request), versions=versions, result=result)


# The wire may contain paths, environment values or exception text. Only
# host-owned labels and the actual process exit code enter public failures.
_REASONS = {
    "dependency_missing": "required package unavailable",
    "version_mismatch": "qldpc version mismatch",
    "backend_error": "worker execution failed",
    "budget_exhausted": "resource limit exceeded",
    "invalid_input": "invalid comparison request",
    "invalid_response": "invalid worker response",
    "timeout": "worker deadline",
    "response_too_large": "response byte limit",
    "quarantined": "comparison checks failed",
}


def _failed(status):
    return dict(status=status, reason=_REASONS[status])


def _check_deadline(deadline):
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise TimeoutError
    return remaining


def _read_pipes(proc, deadline, cap):
    """Bound stdout and stderr together, accepting protocol data only from stdout."""
    data = bytearray()
    total = 0
    with selectors.DefaultSelector() as selector:
        for pipe in (proc.stdout, proc.stderr):
            selector.register(pipe, selectors.EVENT_READ)
        while selector.get_map():
            events = selector.select(_check_deadline(deadline))
            if not events:
                raise TimeoutError
            for key, _ in events:
                chunk = os.read(key.fd, min(8192, cap + 1 - total))
                _check_deadline(deadline)
                if not chunk:
                    selector.unregister(key.fd)
                    continue
                total += len(chunk)
                if total > cap:
                    return None
                if key.fileobj is proc.stdout:
                    data.extend(chunk)
    return bytes(data) if total == len(data) else b""


def _decode_response(data):
    response = admit(data)
    require(type(response) is dict and "status" in response, "missing status")
    status = response["status"]
    if status == "completed":
        fields(response, ("status", "request", "versions", "result"))
        return response
    fields(response, ("status", "reason"))
    require(
        status
        in (
            "dependency_missing",
            "version_mismatch",
            "backend_error",
            "budget_exhausted",
            "invalid_input",
        )
        and type(response["reason"]) is str,
        "unknown failure response",
    )
    return _failed(status)


def _receive(command, timeout, cap=CAP, *, deadline=None):
    """One attempt with a single deadline for startup, pipes, exit and admission."""
    if (
        type(timeout) is not int
        or not 1 <= timeout <= MAX_TIMEOUT_MS
        or type(cap) is not int
        or not 1 <= cap <= CAP
    ):
        raise ValueError("invalid process limits")
    end = monotonic() + timeout / 1000
    deadline = end if deadline is None else min(deadline, end)
    try:
        _check_deadline(deadline)
        with subprocess.Popen(
            command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL
        ) as proc:
            try:
                data = _read_pipes(proc, deadline, cap)
                if data is None:
                    return _failed("response_too_large")
                code = proc.wait(timeout=_check_deadline(deadline))
                _check_deadline(deadline)
            finally:
                if proc.poll() is None:
                    proc.kill()
        if code:
            response = _failed("backend_error") | {"exit_code": code}
        else:
            response = _decode_response(data)
    except (TimeoutError, subprocess.TimeoutExpired):
        return _failed("timeout")
    except OSError:
        response = _failed("backend_error")
    except (TypeError, ValueError):
        response = _failed("invalid_response")
    return _failed("timeout") if monotonic() >= deadline else response


def _reserve_maps(code, target_rows, max_map_bits):
    # Mirror row_maps' payload proxy for the two augmented solves per sector.
    source_rows = (code.hx.nrows, code.hz.nrows)
    bits = sum(3 * code.n * (s + t + 2) + 2 * s * t for s, t in zip(source_rows, target_rows))
    if bits > max_map_bits:
        raise adapter.BudgetExceeded("row-map bit limit")
    return bits


def _relation(code, result, limits, name, *, max_map_bits=MAX_MAP_BITS):
    fields(result, ("target", "constructor"))
    expected = dict(zip(FAMILIES, ("SteaneCode", "HGPCode", "ToricCode", "BBCode")))
    require(result["constructor"] == expected[name], "wrong constructor")
    raw = result["target"]
    fields(raw, ("n", "hx", "hz"))
    require(
        type(raw["n"]) is int
        and raw["n"] == code.n
        and all(
            type(raw[key]) is list and all(type(row) is int for row in raw[key])
            for key in ("hx", "hz")
        ),
        "wrong target",
    )
    limits.shape(len(raw["hx"]), len(raw["hz"]), code.n)
    _reserve_maps(code, (len(raw["hx"]), len(raw["hz"])), max_map_bits)
    other = CSSCode(*(BinaryMatrix(raw[key], code.n) for key in ("hx", "hz")))
    permutation = list(range(code.n))
    mapped = permute_qubits(code, permutation)
    maps = row_maps(mapped, other, max_bits=max_map_bits, max_axis=limits.max_axis)
    verify_row_equivalence(mapped, other, maps)
    return dict(permutation=permutation, maps=maps, identical=same_css_presentation(mapped, other))


def _check(code, result, budget, case):
    fields(result, ("direct", "adapter", "timing_ns"))
    for item in result.values():
        require(type(item) is dict, "invalid result")
    fields(result["timing_ns"], ("direct", "adapter"))
    for times in result["timing_ns"].values():
        require(
            type(times) is list
            and len(times) == 6
            and all(type(t) is int and t > 0 for t in times),
            "invalid timings",
        )
    for key in ("direct", "adapter"):
        fields(result[key], ("x", "z"))
    native = {}
    for s in "xz":
        distance = css_distance(code, s, max_weight=code.n, max_candidates=NATIVE_CAP)
        k = budget["k"]
        require(distance.status == ("exact" if k else "no_logicals"), "native incomplete")
        d = distance.distance
        require(
            (code.n, k, d) == (case.expected_n, case.expected_k, getattr(case, "expected_d" + s)),
            "catalog disagreement",
        )
        native[s] = asdict(distance)
        if k:
            cert = certify_css_logical(code, s, distance.witness)
            require(verify_css_logical(code, cert) and cert.weight == d, "invalid witness")
            native[s]["certificate"] = asdict(cert)
        direct = dict(
            rank=budget["rank"],
            k=k,
            value=d,
            return_type="int" if k else "NoDistance",
            retained=adapter.packed(code),
            sector=s,
            method="brute_force",
            cutoff=0,
            before=None if k else "NO_DISTANCE",
        )
        require(digest(result["direct"][s]) == digest(direct), "direct mismatch")
        item = result["adapter"][s]
        require(type(item) is dict, "invalid observation")
        pair = item.get("pair")
        if k:
            adapter.check_candidate(code, pair)
        else:
            require(pair is None, "spurious logical")
        expected = dict(
            **direct,
            source=digest(adapter.packed(code)),
            version=adapter.VERSION,
            object_type="CSSCode",
            resolved="brute_force" if k else "known_no_logicals",
            after=d if k else "NO_DISTANCE",
            guarantee="producer_exact" if k else "no_logicals",
            elapsed_ns=integer(item.get("elapsed_ns"), "elapsed_ns"),
            pair=pair,
        )
        require(digest(item) == digest(expected), "adapter mismatch")
        require(item["elapsed_ns"] > 0, "invalid sector timing")
    elapsed = sum(result["adapter"][s]["elapsed_ns"] for s in "xz")
    require(elapsed <= result["timing_ns"]["adapter"][0], "inconsistent nested timings")
    return native


def compare(
    name, kind="same", *, limits=adapter.Limits(), timeout_ms=60000, max_map_bits=MAX_MAP_BITS
):
    request = dict(
        case=name,
        kind=kind,
        limits=asdict(limits),
    )
    row = dict(
        schema=SCHEMA,
        request=request,
        timeout_ms=timeout_ms,
        response_bytes=CAP,
        max_map_bits=max_map_bits,
        native_candidates=NATIVE_CAP,
        attempts=0,
    )
    if (
        type(timeout_ms) is not int
        or not 1 <= timeout_ms <= MAX_TIMEOUT_MS
        or type(max_map_bits) is not int
        or not 0 <= max_map_bits <= MAX_MAP_BITS
    ):
        raise ValueError("invalid host limits")
    try:
        request["source"] = digest(adapter.packed(_build(name, limits)))
        code, _, budget = _task(request)
        if kind == "family":
            # These four recipes have the source row counts. Check the real
            # counts again before allocating any row map.
            row["expected_map_bits"] = _reserve_maps(
                code, (code.hx.nrows, code.hz.nrows), max_map_bits
            )
    except adapter.BudgetExceeded:
        return row | _failed("budget_exhausted")
    except ValueError:
        return row | _failed("invalid_input")
    row.update(input=adapter.packed(code), budget=budget, attempts=1)
    command = [
        sys.executable,
        "-B",
        *(["-S"] if sys.flags.no_site else []),
        str(Path(__file__).resolve()),
        "--worker",
        canonical_bytes(request).decode(),
    ]
    deadline = monotonic() + timeout_ms / 1000
    start = perf_counter_ns()
    response = _receive(command, timeout_ms, deadline=deadline)
    row.update(worker_ns=perf_counter_ns() - start)
    if monotonic() >= deadline:
        response = _failed("timeout")
    row["foreign"] = response
    if response["status"] != "completed":
        return row | dict(status=response["status"])
    start = perf_counter_ns()
    try:
        fields(response, ("status", "request", "versions", "result"))
        require(response["request"] == digest(request), "response source mismatch")
        versions = response["versions"]
        fields(versions, ("qldpc", "numpy", "galois", "numba"))
        require(
            versions["qldpc"] == adapter.VERSION
            and all(type(v) is str and v.strip() for v in versions.values()),
            "invalid worker versions",
        )
        _check_deadline(deadline)
        if kind == "same":
            row.update(
                native=_check(code, response["result"], budget, CASES[name]), status="matched"
            )
        else:
            row.update(
                relation=_relation(
                    code, response["result"], limits, name, max_map_bits=max_map_bits
                ),
                status="verified_relation",
            )
    except TimeoutError:
        return row | dict(status="timeout", foreign=_failed("timeout"))
    except adapter.BudgetExceeded:
        row.update(_failed("budget_exhausted"))
    except (ValueError, TypeError, KeyError):
        row.update(_failed("quarantined"))
    row["check_ns"] = perf_counter_ns() - start
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", help=argparse.SUPPRESS)
    parser.add_argument("--timeout-ms", type=int, default=60000)
    args = parser.parse_args()
    if not 1 <= args.timeout_ms <= MAX_TIMEOUT_MS:
        parser.error(f"--timeout-ms must be between 1 and {MAX_TIMEOUT_MS}")
    if args.worker is not None:
        try:
            result = worker(args.worker)
        except InvalidRequest:
            result = _failed("invalid_input")
        except adapter.VersionMismatch:
            result = _failed("version_mismatch")
        except ImportError:
            result = _failed("dependency_missing")
        except adapter.BudgetExceeded:
            result = _failed("budget_exhausted")
        except Exception:
            result = _failed("backend_error")
        print(canonical_bytes(result).decode())
        return 0
    ok = True
    for kind, names in (("same", CASES), ("family", FAMILIES)):
        for name in names:
            row = compare(name, kind, timeout_ms=args.timeout_ms)
            print(json.dumps(row, allow_nan=False, sort_keys=True), flush=True)
            ok &= row["status"] in ("matched", "verified_relation")
    return 0 if ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
