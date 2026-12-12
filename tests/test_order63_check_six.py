"""Cross-check the fixed trial's standard-library minimum-correction verifier."""
from importlib import import_module
from itertools import product
import json
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.fixture
def check(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    return import_module("order63_decoding.check_six")


def test_recorded_error_is_the_unique_minimum_under_both_weight_models(check):
    command = [sys.executable, "-I", "-S", check.__file__]
    result = json.loads(subprocess.check_output(command, timeout=30))
    assert result["status"] == "verified" and (result["n"], result["k"]) == (126, 30)
    assert (result["trial_index"], result["seed"], result["probability"]) == (1799, 2097611, 0.05)
    assert result["syndrome"] == {"sx": "0x12047144800a0ae8", "sz": "0x1018d001004000"}
    for key, sites in (("x", [39, 107]), ("z", [38, 39, 107, 110, 120, 122])):
        assert result["error"][key] == hex(sum(1 << i for i in sites))
    for key, weight in (("x", 2), ("z", 6), ("joint", 6)):
        minimum = result[key]
        assert minimum["minimum_weight"] == weight and minimum["minimizing_corrections"] == 1
        assert minimum["stabilizer_residuals"] == minimum["zero_residuals"] == 1
        assert minimum["logical_residuals"] == 0
    assert result["joint"]["submasks"] == 64
    assert result["z"]["peak_prefixes"] == 302621 and result["z"]["half_visits"] == 946372
    failure = result["osd0"]
    assert failure["correction"]["x"] == result["error"]["x"]
    assert failure["correction"]["z"] == "0x124401c000081800008338100011d88"
    assert failure["residual_z"] == "0x424081c000081800008334100011d88"
    assert failure["dual_x"] == "0x8eb138b01ec87" and failure["overlap"] == 9
    assert failure["z_weight"] == failure["residual_weight"] == 24
    assert failure["outcome"] == "logical_failure"


def test_all_small_two_row_maps_include_dependent_checks_and_impossible_syndromes(check):
    for n in range(5):
        for a, b in product(range(1 << n), repeat=2):
            for target in range(4):
                feasible = [w for w in range(1 << n) if (a & w).bit_count() % 2 == target % 2
                            and (b & w).bit_count() % 2 == target // 2]
                minimum = min(map(int.bit_count, feasible), default=None)
                expected = [w for w in feasible if w.bit_count() == minimum]
                actual, _ = check.binary_minima(n, (a, b), target)
                assert actual == expected


def test_all_six_site_ties_are_retained_exactly_once(check):
    rows = tuple(3 << (2 * i) for i in range(6))
    words, _ = check.binary_minima(12, rows, 63)
    expected = [w for w in range(1 << 12) if all((w & row).bit_count() == 1 for row in rows)]
    assert len(expected) == 64 and words == expected
    assert check.binary_minima(12, rows, 63, through=5)[0] == []


def test_ties_distinguish_stabilizer_degeneracy_from_logical_ambiguity(check):
    xs, _ = check.binary_minima(4, (15,), 1)
    report = check._classify([(x, 0) for x in xs], (1, 0), (check._basis([3]), check._basis([15])))
    assert report == dict(minimum_weight=1, minimizing_corrections=4, stabilizer_residuals=2,
                          zero_residuals=1, logical_residuals=2)
    # An X word heavier than its binary minimum can still fit the Z support.
    zs, _ = check.binary_minima(3, (1, 6), 3)
    pairs, visits = check._joint(zs, (), 0)
    assert visits == 8 and sorted(pairs) == [(x, z) for x in range(8) for z in (3, 5) if x | z == z]


def test_limits_refuse_instead_of_dropping_minimizers(check, monkeypatch):
    for name in ("MAX_VISITS", "MAX_PREFIXES", "MAX_SOLUTIONS"):
        with monkeypatch.context() as patch:
            patch.setattr(check, name, 0 if name != "MAX_SOLUTIONS" else 1)
            with pytest.raises(ValueError, match="limit"):
                check.binary_minima(2, (3,), 1)
    for args in ((127, (), 0), (4, (16,), 1), (4, (1,), True), (4, (1,), 2)):
        with pytest.raises(ValueError):
            check.binary_minima(*args)
    with pytest.raises(ValueError):
        check.binary_minima(7, (1,), 1, through=7)


@pytest.mark.parametrize("name", ["OSD_Z", "RESIDUAL_Z", "DUAL_X"])
def test_altered_physical_evidence_fails_before_minimization(check, name, monkeypatch):
    monkeypatch.setattr(check, name, 0)
    with pytest.raises(ValueError, match="witness"):
        check.verify()
