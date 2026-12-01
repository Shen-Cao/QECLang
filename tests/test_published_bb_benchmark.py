import importlib.util
from importlib import metadata
from pathlib import Path
import sys

import pytest

from qeclang.catalog.published_bb import build_published_bb
from qeclang.io import to_dict
from qeclang.transforms import permute_qubits


@pytest.fixture
def campaign():
    file = Path(__file__).parents[1] / "scripts/benchmark_published_bb.py"
    spec = importlib.util.spec_from_file_location("published_bb_benchmark", file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_foreign_worker_rejects_distance_hints_before_optional_imports(campaign):
    with pytest.raises(ValueError, match="worker request"):
        campaign.foreign_worker({"orders": [6, 6], "a_terms": [], "b_terms": [], "distance": 6})


def test_native_failure_is_retained(campaign, monkeypatch):
    def fail(*args, **kwargs):
        raise ValueError("controlled audit failure")
    monkeypatch.setattr(campaign, "audit_published_bb", fail)
    limits, region = campaign.policies()
    result = campaign.specimen("bb_72", limits, region, Path("unused"), 1)
    assert result["status"] == "failed"
    assert result["error"] == {"type": "ValueError", "reason": "controlled audit failure"}


def test_external_parameter_agreement_requires_actual_raw_relation(campaign):
    code = build_published_bb("bb_72").lower(max_bits=2_000_000, max_blocks=4, max_sites=288)
    ranks = code.hx.rank(), code.hz.rank()
    parameters = {"n": code.n, "k": code.n-sum(ranks), "rank_x": ranks[0], "rank_z": ranks[1]}
    audit = {"assessment": parameters}
    foreign = {"status": "observed", **parameters, "code": to_dict(code)}
    result = campaign.compare_foreign("bb_72", audit, foreign)
    assert result["status"] == "verified_relation" and result["identical_ordered_checks"]
    other = permute_qubits(code, [1, 0] + list(range(2, code.n)))
    foreign["code"] = to_dict(other)
    result = campaign.compare_foreign("bb_72", audit, foreign)
    assert result["rank_comparison"] == "all_four_parameters_match"
    assert result["status"] == "unresolved_relation"


def test_pinned_foreign_constructor_reproduces_the_144_qubit_check_order(campaign, monkeypatch):
    try:
        version = metadata.version('qldpc')
    except metadata.PackageNotFoundError:
        pytest.skip('optional qldpc backend unavailable')
    if version != campaign.PINNED_QLDPC:
        pytest.skip('requires the pinned qldpc comparison backend')
    monkeypatch.setenv('PYTHONPATH', str(Path(__file__).parents[1] / 'src'))
    result = campaign.foreign_call('bb_144', Path(sys.executable), 60)
    assert result['status'] == 'observed', result
    assert (result['n'], result['k'], result['rank_x'], result['rank_z']) == (144, 12, 66, 66)
    code = build_published_bb('bb_144').lower()
    assert (result['code']['hx'], result['code']['hz']) == (to_dict(code)['hx'], to_dict(code)['hz'])


def test_large_case_control_never_invokes_foreign_distance_or_constructor(campaign, monkeypatch):
    monkeypatch.setattr(campaign, "audit_published_bb", lambda *args, **kwargs: {
        "status": "partial", "assessment": None, "reason": "physical construction exceeds audit axis"})
    def forbidden(*args, **kwargs):
        raise AssertionError("admission-refused code must not enter a foreign worker")
    monkeypatch.setattr(campaign, "foreign_call", forbidden)
    limits, region = campaign.policies()
    row = campaign.specimen("bb_360", limits, region, Path("unused"), 1, control="physical_axis_refusal")
    assert row["status"] == "expected_admission_refusal"
