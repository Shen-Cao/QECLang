"""Compare exact class decisions with all-syndrome and stabilizer-coset enumerations."""
import argparse
from fractions import Fraction
from hashlib import sha256
import json
from time import process_time_ns

from qeclang.algebra.binary import set_bits
from qeclang.constructions import simplex_repetition
from qeclang.decoding.simplex import decode_simplex_posterior, decode_simplex_trellis
from qeclang.workflow.json_input import canonical_json
from .benchmark import _provenance
from .posterior_oracle import posterior_oracle
from .posterior_table import all_syndromes


def _ratio(numerator, denominator):
    f = Fraction(numerator, denominator)
    return [f.numerator, f.denominator]


def census(m, length, numerator, denominator):
    """Visit every syndrome and check the optimized and restricted success masses."""
    channel = dict(numerator=numerator, denominator=denominator)
    reference = all_syndromes(m, length, **channel)
    digest = sha256()
    best = restricted = total = strict = impossible = 0
    rows = reference.pop("rows")
    for mask, row in enumerate(rows):
        result = decode_simplex_posterior(m, list(set_bits(mask)), length, **channel)
        if row != {k: result[k] for k in ("class_minima", "masses")}:
            raise ArithmeticError("syndrome transfer and independent convolution disagree")
        digest.update((canonical_json(result)+"\n").encode("ascii"))
        if result["status"] == "impossible_observation":
            impossible += 1
            continue
        best += result["masses"][result["label"]]
        restricted += max(result["masses"][i] for i in result["minimum_labels"])
        total += result["normalizer"]
        strict += result["strict_reversal"]
    if reference != dict(total_mass=total, map_success_mass=best, best_minimum_success_mass=restricted,
                         strict_reversals=strict, impossible_observations=impossible):
        raise ArithmeticError("unconditional success mass differs from the independent oracle")
    return dict(m=m, length=length, probability=[numerator, denominator], syndromes=len(rows), **reference,
                map_success=_ratio(best, total), best_minimum_success=_ratio(restricted, total),
                improvement=_ratio(best-restricted, total), outcomes_sha256=digest.hexdigest())


def example():
    syndrome = [0, 2, 4, 6]
    channel = dict(numerator=1, denominator=4)
    checked = posterior_oracle(3, syndrome, 3, **channel)
    observed = decode_simplex_posterior(3, syndrome, 3, **channel)
    light = decode_simplex_trellis(3, syndrome, 3)
    if (not observed["strict_reversal"] or observed["map_labels"] != [0]
            or observed["minimum_labels"] != [5] or observed["masses"] != checked["masses"]
            or observed["class_minima"] != checked["class_minima"]
            or observed["class_minimizers"] != [v[k] for v, k in
                                                zip(checked["spectra"], checked["class_minima"], strict=True)]):
        raise ArithmeticError("the explicit cosets did not reproduce the strict class reversal")
    code = simplex_repetition(3, 3).to_packed()
    original, chosen = [sum(1 << i for i in item["correction"]) for item in (light, observed)]
    if (code.hx.matvec(original) != 85 or code.hx.matvec(chosen) != 85
            or code.hz.contains(original ^ chosen) or light["multiplicity"] != 1):
        raise ArithmeticError("example corrections failed the ordered physical checks")
    return dict(physical=light, posterior=observed, enumerated=checked)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke", action="store_true")
    smoke = parser.parse_args(argv).smoke
    cases = [(2, 3, 0, 1), (2, 3, 1, 1), (3, 2, 1, 2)]
    if not smoke:
        cases.extend((3, 3, 1, d) for d in (10, 5, 4))
    inputs = _provenance()

    def emit(kind, **fields):
        print(json.dumps(dict(schema="qeclang.simplex_posterior_benchmark.v1", kind=kind, **fields),
                         sort_keys=True, allow_nan=False), flush=True)

    try:
        emit("protocol", cases=cases, smoke=smoke, **inputs)
        emit("example", **example())
        for args in cases:
            start = process_time_ns()
            record = census(*args)
            emit("census", **record, cpu_ns=process_time_ns()-start)
        if not smoke:
            for a in (1, 2, 3):
                start = process_time_ns()
                result = decode_simplex_posterior(4, list(range(0, 88, 8)), numerator=a, denominator=8)
                emit("large", result=result, cpu_ns=process_time_ns()-start)
        if _provenance() != inputs:
            raise ArithmeticError("sources changed during campaign")
        emit("summary", valid_campaign=True)
        return 0
    except (ValueError, ArithmeticError, TypeError, OSError) as exc:
        emit("summary", valid_campaign=False, reason=str(exc)[:512])
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
