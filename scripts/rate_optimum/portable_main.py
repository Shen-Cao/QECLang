"""Verify the bundled order-63 theorem with the Python standard library."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
from zipfile import BadZipFile, ZipFile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    import compact_check

    try:
        archive = Path(sys.argv[0])
        with ZipFile(archive) as bundle:
            if bundle.namelist().count("certificate.json") != 1:
                raise ValueError("expected exactly one proof")
            with bundle.open("certificate.json") as stream:
                raw = stream.read(compact_check.MAX_BYTES + 1)
        proof = compact_check.parse(raw)
        verified = compact_check.verify_data(proof)
        verified["certificate_sha256"] = sha256(raw).hexdigest()
    except (ValueError, KeyError, TypeError, BadZipFile, OSError, RecursionError, ArithmeticError) as exc:
        verified = {"status": "invalid", "reason": str(exc)}
    print(json.dumps(verified, sort_keys=True, allow_nan=False))
    return 0 if verified["status"] == "verified" else 2


if __name__ == "__main__":
    raise SystemExit(main())
