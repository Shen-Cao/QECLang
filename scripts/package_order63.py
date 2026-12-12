"""Verify a compact order-63 certificate and package an isolated Python reader."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZIP_STORED, ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parent
MODULES = ("check_126.py", "independent_upper.py", "compact_common.py", "compact_check.py")


def _bundle(certificate):
    """Fix all ZIP metadata and store source verbatim to avoid compressor variation."""
    sources = ROOT / "rate_optimum"
    files = {name: (sources / name).read_bytes() for name in MODULES}
    files["__main__.py"] = (sources / "portable_main.py").read_bytes()
    files["LICENSE"] = (ROOT.parent / "LICENSE").read_bytes()
    files["certificate.json"] = certificate
    result = BytesIO()
    with ZipFile(result, "w", compression=ZIP_STORED) as archive:
        for name, contents in sorted(files.items()):
            entry = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, contents)
    return result.getvalue()


def package(source, output):
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from rate_optimum import compact_check

    with source.open("rb") as stream:
        proof = compact_check.parse(stream.read(compact_check.MAX_BYTES + 1))
    canonical = (json.dumps(proof, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode("ascii")
    verified = compact_check.verify_data(proof)
    if verified["status"] != "verified":
        raise ValueError("incomplete compact proof")
    data = _bundle(canonical)
    with output.open("xb") as stream:
        stream.write(data)
    return dict(status="packaged", bytes=len(data), sha256=sha256(data).hexdigest(),
                certificate_bytes=len(canonical), certificate_sha256=sha256(canonical).hexdigest(),
                maximum=verified["maximum"], attaining_pairs=verified["attaining_pairs"])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("certificate", type=Path, help="compact JSON witness list")
    parser.add_argument("output", type=Path, help="new standalone .pyz file")
    args = parser.parse_args(argv)
    try:
        result = package(args.certificate, args.output)
    except (ValueError, KeyError, TypeError, OSError, RecursionError, ArithmeticError) as exc:
        result = dict(status="refused", reason=str(exc))
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 0 if result["status"] == "packaged" else 2


if __name__ == "__main__":
    raise SystemExit(main())
