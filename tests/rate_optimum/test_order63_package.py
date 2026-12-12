"""Packaging tests use a rejected witness table to avoid a second full census."""
from importlib import import_module
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

import pytest


ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def bundler(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    return import_module("package_order63")


def test_archive_sources_and_timestamps_are_stable(bundler):
    payload = b'{"schema":"wrong"}'
    first = bundler._bundle(payload)
    assert first == bundler._bundle(payload)
    with ZipFile(BytesIO(first)) as archive:
        assert set(archive.namelist()) == {*bundler.MODULES, "__main__.py", "LICENSE", "certificate.json"}
        assert not archive.testzip()
        assert archive.read("certificate.json") == payload
        assert archive.read("LICENSE") == (ROOT / "LICENSE").read_bytes()
        for name in bundler.MODULES:
            assert archive.read(name) == (ROOT / "scripts" / "rate_optimum" / name).read_bytes()
        assert all(item.date_time == (1980, 1, 1, 0, 0, 0) for item in archive.infolist())


def test_invalid_untrusted_data_never_publishes_or_overwrites(tmp_path, bundler, capsys):
    path = tmp_path / "bad.json"
    path.write_bytes(b'{"common":[],"operators":[]}')
    target = tmp_path / "standalone.pyz"
    assert bundler.main([str(path), str(target)]) == 2
    assert json.loads(capsys.readouterr().out)["status"] == "refused"
    assert not target.exists()
    target.write_bytes(b"existing")
    assert bundler.main([str(path), str(target)]) == 2
    assert target.read_bytes() == b"existing"


@pytest.mark.parametrize("payload", [b"{}", b"{" + b" " * 65536 + b"}"])
def test_bundle_without_site_packages_rejects_bad_data(payload, tmp_path, bundler):
    file = tmp_path / "bad.pyz"
    file.write_bytes(bundler._bundle(payload))
    result = subprocess.run([sys.executable, "-I", "-S", str(file)], cwd=tmp_path, capture_output=True,
                            timeout=20, text=True, check=False)
    assert result.returncode == 2, result.stderr
    denied = json.loads(result.stdout)
    assert denied["status"] == "invalid" and "maximum" not in denied
