"""Cross-check complete class polynomials and certified half-interval decisions."""
import argparse
from collections import Counter
from fractions import Fraction
from hashlib import sha256
import json
from time import process_time_ns

from qeclang.algebra.binary import set_bits
from qeclang.analysis.posterior_crossing import analyze_crossing
from qeclang.decoding.simplex import simplex_spectra
from qeclang.workflow.json_input import canonical_json
from .benchmark import _provenance
from .check_crossing import verify
from .posterior_table import all_syndromes


def reference_spectra(m, b):
    """Recover coefficients by physical column convolution at a different exact base."""
    if (m, b) not in ((3, 2), (3, 3)):
        raise ValueError("the reference census is bounded to two small products")
    n = (1 << m)-1
    width = n*b+(n-m)*(b-1)
    base = 1 << (width+1)
    table = all_syndromes(m, b, numerator=base, denominator=base+1)
    for record in table["rows"]:
        spectra = []
        for mass in record["masses"]:
            row = []
            for _ in range(width+1):
                mass, digit = divmod(mass, base)
                row.append(digit)
            if mass or sum(row) != 1 << (n*(b-1)):
                raise ArithmeticError("wrong physical spectrum size")
            spectra.append(row)
        yield spectra


def _at(report, p):
    if report["status"] == "constant":
        return report["lower_labels"]
    cut = report["crossing"]
    if cut is None:
        return None
    if p < Fraction(*cut["lower"]):
        return report["lower_labels"]
    if p > Fraction(*cut["upper"]):
        return report["upper_labels"]
    if cut["exact_dyadic"]:
        return cut["at_crossing"]
    return None


def _evaluate(spectra, a, d):
    degree = len(spectra[0])-1
    factors = [a**w * (d-a)**(degree-w) for w in range(degree+1)]
    masses = [sum(k*x for k, x in zip(row, factors, strict=True)) for row in spectra]
    best = max(masses)
    return [label for label, mass in enumerate(masses) if mass == best]


def census(m, b):
    result = Counter()
    probes = {d: Counter() for d in (10, 5, 4)}
    digest = sha256()
    unresolved, example = [], None
    start = process_time_ns()
    for key, reference in enumerate(reference_spectra(m, b)):
        spectra = simplex_spectra(m, list(set_bits(key)), b)["spectra"]
        if spectra != reference:
            raise ArithmeticError(f"physical coefficient mismatch for syndrome {key}")
        report = analyze_crossing(spectra)
        digest.update((canonical_json(report)+"\n").encode("ascii"))
        result[report["status"]] += 1
        if report["status"] == "unresolved":
            unresolved.append(key)
        if (m, b, key) == (3, 3, 85):
            fixed = verify()
            if (spectra != fixed["spectra"] or report["lower_labels"] != [5]
                    or report["upper_labels"] != [0] or report["crossing"]["coefficients"]
                    != fixed["checks"]["crossing_coefficients"]):
                raise ArithmeticError("fixed crossing differs from the independent enumeration")
            example = report
        least = [next(w for w, count in enumerate(row) if count) for row in spectra]
        for d, counts in probes.items():
            actual = _evaluate(reference, 1, d)
            decision = _at(report, Fraction(1, d))
            if decision is not None and actual != decision:
                raise ArithmeticError("whole-interval decision differs from direct evaluation")
            counts["compared"] += decision is not None
            counts["strict_reversals"] += min(least[i] for i in actual) > min(least)
    if sum(result.values()) != 1 << (4*b):
        raise ArithmeticError("incomplete physical syndrome sweep")
    return dict(m=m, length=b, counts=result, unresolved=unresolved, probes=probes, example=example,
                result_sha256=digest.hexdigest(), cpu_ns=process_time_ns()-start)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke", action="store_true", help="only the 18-site product")
    args = parser.parse_args(argv)
    before = _provenance()
    try:
        reports = [census(3, b) for b in ((2,) if args.smoke else (2, 3))]
        if before != _provenance():
            raise ArithmeticError("source changed during census")
        result = dict(schema="qeclang.crossover_census.v1", status="checked", results=reports, **before)
    except (ArithmeticError, ValueError, TypeError, OSError) as exc:
        result = dict(status="refused", reason=str(exc)[:512])
    print(json.dumps(result, allow_nan=False, sort_keys=True))
    return 0 if result["status"] == "checked" else 2


if __name__ == "__main__":
    raise SystemExit(main())
