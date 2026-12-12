"""Compare original and branch-refined decoders on fresh shared order-63 errors."""
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import json
from multiprocessing import get_context
from pathlib import Path

from .protocol import CASES, condition, design, effects, provenance


def _run(jobs, workers):
    if workers == 1:
        for job in jobs:
            yield condition(*job)
        return
    with ProcessPoolExecutor(max_workers=workers, mp_context=get_context("spawn")) as pool:
        pending = [pool.submit(condition, *job) for job in jobs]
        for future in as_completed(pending):
            yield future.result()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path, help="fresh transcript directory")
    parser.add_argument("--workers", type=int, choices=(1, 2, 4), default=1)
    parser.add_argument("--smoke", action="store_true", help="eight pairs per case and separate seeds")
    parser.add_argument("--inspect", action="store_true", help="replay existing files in --output-dir")
    args = parser.parse_args(argv)
    directory = args.output_dir
    header = {"schema": "qeclang.bp_branch_study.v1", "mode": "smoke" if args.smoke else "held_out",
              "inspect": args.inspect}

    def emit(kind, **fields):
        print(json.dumps({**header, "kind": kind, **fields}, sort_keys=True, allow_nan=False), flush=True)

    try:
        if not args.inspect:
            directory.mkdir(parents=True, exist_ok=False)
        start = provenance()
        settings = design(args.smoke)
        emit("protocol", workers=args.workers, **start, **settings)
        noise = list(zip(settings["noise"], settings["seeds"], strict=True))
        jobs = [(directory, case, p, seed, settings["trials"], args.inspect)
                for p, seed in noise for case in CASES]
        records = {}
        for row in _run(jobs, args.workers):
            records[(row["case"], row["seed"])] = row
            emit("condition", **row)
        comparisons = [effects(directory, records, p, seed, settings["trials"]) for p, seed in noise]
        if provenance() != start or sum(len(r["effects"]) for r in comparisons) != settings["effect_count"]:
            raise ArithmeticError("sources changed or effect family is incomplete")
        emit("summary", valid_campaign=True, comparisons=comparisons)
        return 0
    except Exception as exc:
        emit("summary", valid_campaign=False, error=type(exc).__name__, reason=str(exc)[:512])
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
