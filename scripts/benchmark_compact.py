"""Build and check a portable proof of the order-63 result in isolated Python."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter_ns


ROOT = Path(__file__).resolve().parent
SOURCES = ROOT / "rate_optimum"


def _run(directory, path, *arguments):
    start = perf_counter_ns()
    result = subprocess.run([sys.executable, "-I", "-S", str(path), *map(str, arguments)],
                            cwd=directory, capture_output=True, check=False, timeout=180)
    if result.returncode:
        detail = (result.stderr or result.stdout).decode("utf-8", "replace")
        raise ValueError(f"{path.name} exited {result.returncode}: {detail[:1024]}")
    return result.stdout, perf_counter_ns()-start


def _identity(payload):
    return {"bytes": len(payload), "sha256": sha256(payload).hexdigest()}


def _full_hash(path):
    digest = sha256()
    remaining = 64_000_000
    with path.open("rb") as stream:
        while chunk := stream.read(min(remaining + 1, 65_536)):
            remaining -= len(chunk)
            if remaining < 0:
                raise ValueError("full evidence exceeds 64,000,000 bytes")
            digest.update(chunk)
    return digest.hexdigest()


def _confirm(result):
    expected = dict(status="verified", maximum=10, attaining_anchored_pairs=900, attaining_pairs=142884,
                    eligible_anchored_pairs=788000, eligible_pairs=125102880,
                    unchecked_anchored_pairs=0, other_max_upper=8)
    if any(result[k] != v for k, v in expected.items()):
        raise ValueError("the submitted proof did not establish the fixed family claim")


def _trial(directory, mode, original):
    timing = {}
    if mode == "extract":
        raw, timing["extract"] = _run(directory, SOURCES / "compact_extract.py", original)
    else:
        raw, timing["generate"] = _run(directory, SOURCES / "compact_generate.py")
    path = directory / (mode + ".json")
    with path.open("xb") as stream:
        stream.write(raw)
    parsed = json.loads(raw)
    inspected, timing["inspect"] = _run(directory, SOURCES / "compact_check.py", path)
    checked = json.loads(inspected)
    _confirm(checked)

    archive = directory / (mode + ".pyz")
    saved, timing["verify_and_package"] = _run(directory, ROOT / "package_order63.py", path, archive)
    packaged = json.loads(saved)
    artifact = _identity(archive.read_bytes())
    if (packaged["status"] != "packaged" or not all(packaged[k] == v for k, v in artifact.items())
            or packaged["certificate_sha256"] != sha256(raw).hexdigest()):
        raise ValueError("package differs from the verified bytes")
    portable, timing["standalone"] = _run(directory, archive)
    replayed = json.loads(portable)
    if replayed != {**checked, "certificate_sha256": packaged["certificate_sha256"]}:
        raise ValueError("bundled and loose checks disagree")
    return dict(kind="proof", method=mode, certificate=_identity(raw), archive=artifact,
                weights=Counter(len(row) for row in parsed["operators"]), nanoseconds=timing, result=checked)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True, help="fresh output directory")
    parser.add_argument("--optimum", type=Path, help="optional full optimum.json to compact and compare")
    args = parser.parse_args(argv)
    directory = args.output_dir.resolve()
    original = args.optimum.resolve() if args.optimum is not None else None
    sources = [ROOT / "benchmark_compact.py", ROOT / "package_order63.py", ROOT.parent / "LICENSE"]
    sources += [SOURCES / name for name in ("check_126.py", "compact_check.py", "compact_common.py",
                                            "compact_extract.py", "compact_generate.py", "independent_upper.py",
                                            "portable_main.py")]

    def hashes():
        return {p.name: sha256(p.read_bytes()).hexdigest() for p in sources}

    def emit(**row):
        print(json.dumps({"schema": "qeclang.order63_portable_campaign.v1", **row},
                         sort_keys=True, allow_nan=False), flush=True)

    try:
        directory.mkdir(parents=True, exist_ok=False)
        initial = hashes()
        full_hash = _full_hash(original) if original else None
        emit(kind="protocol", python=list(sys.version_info[:3]), sources=initial,
             full_sha256=full_hash)
        first = _trial(directory, "generate", None)
        emit(**first)
        if original:
            second = _trial(directory, "extract", original)
            emit(**second)
            if first["result"] != second["result"]:
                raise ValueError("the two proof paths produced different results")
        if initial != hashes() or (original and full_hash != _full_hash(original)):
            raise ValueError("script inputs changed during the campaign")
        emit(kind="summary", valid_campaign=True, compared=bool(original))
        return 0
    except (ValueError, OSError, TypeError, KeyError, subprocess.TimeoutExpired) as exc:
        emit(kind="summary", valid_campaign=False, reason=str(exc))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
