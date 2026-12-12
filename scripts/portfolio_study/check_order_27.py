"""Independent both-sector half-support exclusion for the order-27 construction."""
from dataclasses import asdict
import json
from math import comb
from pathlib import Path

from qeclang.analysis.low_weight import certify_low_weight, check_low_weight
from qeclang.constructions.records import fingerprint, load
from qeclang.provenance import runtime_provenance


def main():
    root = Path(__file__).resolve().parents[2]
    lift = load(root / "examples" / "constructions" / "cyclic_27_weight_four.json")
    code = lift.lower()
    z_sites = [1, 2, 4, 8, 14, 24, 30, 32, 46]
    z = sum(1 << i for i in z_sites)
    x = ((1 << 27) - 1) << 27
    if ((code.n, code.hx.rank(), code.hz.rank()) != (54, 26, 26)
            or z.bit_count() != 9 or (x & z).bit_count() != 3
            or any((row & z).bit_count() % 2 for row in code.hx.rows)
            or any((row & x).bit_count() != 4 for row in code.hz.rows)):
        raise ValueError("unexpected parameters or invalid physical witness")

    policy = dict(max_steps=100_000_000, max_axis=54, max_bits=100_000_000, max_indices=1_000_000)
    out = dict(runtime=runtime_provenance(), source=fingerprint(lift), n=54, k=2, z_sites=z_sites,
               x_dual=hex(x), limits=policy, half_supports_per_sector=sum(comb(54, i) for i in range(5)),
               sectors={})
    valid = True
    for sector in ("x", "z"):
        record = certify_low_weight(code, sector, through=8, **policy)
        review = check_low_weight(code, record, **policy)
        out["sectors"][sector] = {"record": record, "review": asdict(review)}
        valid &= review.status == "checked_exclusion" and review.excluded_through == 8
    out["verified_distance"] = 9 if valid else None
    print(json.dumps(out, sort_keys=True, allow_nan=False))
    return 0 if valid else 2


if __name__ == "__main__":
    raise SystemExit(main())
