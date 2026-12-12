"""Checks for the standalone compact proof parser and both proof obligations."""
from importlib import import_module
import json
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.fixture
def check(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    return import_module("rate_optimum.compact_check")


@pytest.fixture
def sample(check):
    return dict(schema=check.common.SCHEMA, common=["0x208040240209", "0x2040010200081"],
                operators=[[55, 118]])


@pytest.mark.parametrize("change", [
    dict(schema="other"), dict(maximum=10), dict(common=[]), dict(common=["0x1"] * 17),
    dict(common=["0x2", "0x1"]), dict(common=["0x2", "0x2"]), dict(common=["0x01"]),
    dict(common=["0x8000000000000000"]), dict(common=["0x1ff"]), dict(common=[False]),
    dict(operators=[[]]), dict(operators=[[1]] * 513), dict(operators=[list(range(9))]),
    dict(operators=[[0, True]]), dict(operators=[[0, 1.0]]), dict(operators=[[0, 126]]),
    dict(operators=[[-1, 1]]), dict(operators=[[4, 3]]), dict(operators=[[1, 1]]),
])
def test_malformed_certificates_fail_admission(check, sample, change):
    with pytest.raises(ValueError):
        check.parse(json.dumps({**sample, **change}).encode())


def test_byte_boundary_duplicate_keys_and_isolated_cli(check, sample, tmp_path):
    payload = json.dumps(sample).encode()
    assert check.parse(payload.ljust(check.MAX_BYTES)) == sample
    for bad in (payload.ljust(check.MAX_BYTES + 1), b'{"a":0,"a":1}', b'{"a":NaN}', b"\xff", b"{}"):
        with pytest.raises(ValueError):
            check.parse(bad)
    path = tmp_path / "oversized.json"
    path.write_bytes(payload.ljust(check.MAX_BYTES + 1))
    proc = subprocess.run([sys.executable, "-I", "-S", check.__file__, str(path)],
                          capture_output=True, text=True, timeout=10)
    assert proc.returncode == 2 and json.loads(proc.stdout)["status"] == "invalid_certificate"


def _signatures(check, orbit):
    seeds = {s for key in orbit for s in (key & check.algebra.MASK, key >> 63)}
    return {s: check.algebra._gcd(check.algebra.MODULUS, s) for s in seeds}


def test_each_designated_image_has_the_same_dimension_and_physical_rows(check):
    orbit = check.common.winning_images()
    signatures = _signatures(check, orbit)
    assert len(orbit) == 900 and check._unrestricted(len(orbit)) == 142884
    assert check._winner(orbit, signatures) == orbit
    with pytest.raises(ValueError, match="designated orbit"):
        check._winner(orbit - {min(orbit)}, signatures)
    wrong = dict.fromkeys(signatures, 1)
    with pytest.raises(ValueError, match="dimension"):
        check._winner(orbit, wrong)


def test_full_residual_orbit_must_receive_exactly_one_valid_operator(check):
    s = sum(1 << i for i in (0, 1, 14, 16, 22))
    images = list(check.common.images(s, s, 1, 1))
    orbit = {key for key, _ in images}
    signatures = _signatures(check, orbit)
    first, word = min(images)
    sites = list(check.algebra._sites(word))
    pending = orbit.copy()
    assert check._consume(pending, signatures, [sites]) == {len(orbit): 1}
    assert pending == set()
    with pytest.raises(ValueError, match="missing"):
        check._consume(orbit.copy(), signatures, [])
    with pytest.raises(ValueError, match="extra"):
        check._consume(orbit.copy(), signatures, [sites, sites])
    with pytest.raises(ValueError, match="syndrome"):
        check._consume(orbit.copy(), signatures, [[sites[0]]])
    with pytest.raises(ValueError, match="overlap"):
        check._consume(orbit - {max(orbit)}, signatures, [sites])
    assert check._logical(first, word, signatures) == 28


def test_closed_boundary_and_nonproductive_common_word_are_rejected(check, sample, monkeypatch):
    g = 1 | (1 << 21)
    word = g | (g << 63)
    with pytest.raises(ValueError, match="nonmembership"):
        check._logical(word, word, {g: g})
    monkeypatch.setattr(check.algebra, "_catalog", lambda: {g: [g]})
    with pytest.raises(ValueError, match="common mask"):
        check.upper_only({**sample, "common": ["0x1"]})


def test_missing_lower_proof_cannot_certify_attainment(check, sample, monkeypatch):
    upper = dict(status="upper_checked", winning_anchored_pairs=900, winning_pairs=142884)
    monkeypatch.setattr(check, "upper_only", lambda data: upper)
    monkeypatch.setattr(check.code, "verify", lambda: {"status": "incomplete"})
    with pytest.raises(ValueError, match="not established"):
        check.verify_data(sample)
