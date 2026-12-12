"""Match all 29-site decision regions and crossing brackets to a physical oracle."""
from collections import Counter
from fractions import Fraction
from hashlib import sha256
import json
from time import process_time_ns

from qeclang.algebra.binary import set_bits
from qeclang.analysis.posterior_envelope import analyze_envelope
from qeclang.decoding.simplex import simplex_spectra
from qeclang.workflow.json_input import canonical_json
from .benchmark import _provenance
from .check_envelopes import verify


def _compare(cuts, expected, denominator, reflect):
    if len(cuts) != len(expected):
        raise ArithmeticError("wrong number of MAP changes")
    for cut, other in zip(cuts, reversed(expected) if reflect else expected, strict=True):
        lo, hi = Fraction(other["lower"], denominator), Fraction(other["upper"], denominator)
        labels = other["ties"]
        if reflect:
            lo, hi = 1-hi, 1-lo
            labels = sorted(i ^ 7 for i in labels)
        if (Fraction(*cut["lower"]) != lo or Fraction(*cut["upper"]) != hi
                or cut["at_crossing"] != labels):
            raise ArithmeticError("wrong bracket or maximizing tie set")


def census():
    source = _provenance()
    start = process_time_ns()
    oracle = verify()
    middle = process_time_ns()
    sides = ("left", "right")
    counts, pairs = {s: Counter() for s in sides}, Counter()
    cases, decisions = [], []
    for syndrome in range(4096):
        record = simplex_spectra(3, list(set_bits(syndrome)), 3)
        result = analyze_envelope(record["spectra"])
        if result["status"] != "complete":
            raise ArithmeticError(f"incomplete decision at syndrome {syndrome}")
        decision = {k: result[k] for k in ("at_zero", "at_half", "at_one")}
        for side in sides:
            half = result[side]
            decision[side] = half["regions"]
            counts[side][len(half["switches"])] += 1
            pairs[side] += half["pair_count"]
            partner = syndrome if side == "left" else syndrome ^ 1170
            _compare(half["switches"], oracle["lower_switches"][partner], oracle["denominator"], side == "right")
        if decision != oracle["decisions"][syndrome]:
            raise ArithmeticError(f"incorrect MAP class or endpoint at syndrome {syndrome}")
        decisions.append(decision)
        if len(decision["left"]) == 3:
            cases.append(syndrome)
    digest = sha256(canonical_json(decisions).encode("ascii")).hexdigest()
    if digest != oracle["decisions_sha256"] or source != _provenance():
        raise ArithmeticError("decision digest mismatch or changed source")
    return dict(schema="qeclang.simplex_envelope_census.v1", status="verified", syndromes=len(decisions),
                switches_per_half=counts, pair_crossings=pairs, two_switches_below_half=cases,
                oracle_cpu_ns=middle-start, analysis_cpu_ns=process_time_ns()-middle,
                decisions_sha256=digest, **source)


if __name__ == "__main__":
    print(json.dumps(census(), sort_keys=True, allow_nan=False))
