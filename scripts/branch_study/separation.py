"""Reconstruct and certify three weight-nine minima beyond the pair price bound."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from random import Random
from time import perf_counter_ns

from qeclang.decoding import BranchDecoder
from qeclang.decoding.redundant.certificate import check_redundant_minimum
from qeclang.decoding.redundant.obstruction import check_pair_obstruction, propose_pair_obstruction
from qeclang.decoding.redundant.producer import propose_triple_minimum
from qeclang.decoding.simulation import _sample_depolarizing_error
from qeclang.interop.minimum import verify_minimum_literal
from . import protocol
from .check_separation import CASES, SEED, verify
from .replay import _encode


def problems():
    """Recover the original packed sector decisions without relying on stored proof files."""
    code, _ = protocol.presentation(*protocol.CASES["target"])
    rng = Random(SEED)
    for index in range(max(CASES)+1):
        x, z = _sample_depolarizing_error(rng, code.n, .05)
        if index not in CASES:
            continue
        checks, error = (code.hz, x) if CASES[index] == "x" else (code.hx, z)
        syndrome = checks.matvec(error)
        result = BranchDecoder(checks, **protocol.OPTIONS).decode(syndrome)
        if not result.success or result.weight != 9:
            raise ArithmeticError("failed to reproduce the original weight-nine solution")
        yield index, checks, syndrome, result.error


def _save(path, record):
    payload = _encode(record)
    with path.open("xb") as stream:
        stream.write(payload)
    return dict(bytes=len(payload), sha256=sha256(payload).hexdigest())


def generate(directory, *, project=None):
    directory.mkdir(parents=True, exist_ok=False)
    costs = []
    for index, checks, syndrome, correction in problems():
        start = perf_counter_ns()
        negative = propose_pair_obstruction(checks, syndrome, correction)
        middle = perf_counter_ns()
        positive = propose_triple_minimum(checks, syndrome, correction, max_rows=2048)
        end = perf_counter_ns()
        if negative is None or positive is None:
            return dict(status="inconclusive", index=index, obstruction=negative is not None,
                        minimum=positive is not None, reason="a price proposal did not produce evidence")
        check_pair_obstruction(checks, syndrome, correction, negative)
        check_redundant_minimum(checks, syndrome, positive)
        if positive.get("proof", {}).get("correction") != hex(correction):
            raise ArithmeticError("the extension did not certify the original word")
        row = dict(index=index, obstruction_ns=middle-start, minimum_ns=end-middle,
                   obstruction=_save(directory/f"{index}-obstruction.json", negative),
                   minimum=_save(directory/f"{index}-minimum.json", positive))
        if project is not None:
            begin = perf_counter_ns()
            row["lean"] = verify_minimum_literal(checks, syndrome, positive, project=project)
            row["lean_ns"] = perf_counter_ns()-begin
        costs.append(row)
    verified = verify(directory)
    return dict(schema="qeclang.order63_separation.v1", **verified, costs=costs, seed=SEED,
                probability=.05, max_rows=2048, fresh_samples=False, **protocol.provenance())


def main(argv=None):
    import subprocess

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path, help="fresh directory for six certificates")
    parser.add_argument("--lean-project", type=Path, help="trusted local Lake project for the three minimum proofs")
    args = parser.parse_args(argv)
    try:
        result = generate(args.output_dir, project=args.lean_project)
    except (OSError, TypeError, ValueError, ArithmeticError, subprocess.SubprocessError) as exc:
        result = dict(status="refused", reason=str(exc)[:512])
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 0 if result["status"] == "verified" else 2


if __name__ == "__main__":
    raise SystemExit(main())
