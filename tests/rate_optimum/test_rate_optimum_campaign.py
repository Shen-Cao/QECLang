from hashlib import sha256
from importlib import import_module
import json
from pathlib import Path

import pytest

from qeclang.constructions.cyclic_domain import CyclicDivisorSpec
from qeclang.constructions.cyclic_rate import CyclicRateSpec
from qeclang.experiments.domain_coverage import evaluate_domain_coverage
from qeclang.experiments.rate_screen import screen_cyclic_rate


@pytest.fixture
def campaign(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[2] / "scripts"))
    return import_module("benchmark_rate_optimum")


def test_unequal_weight_smoke_writes_independently_readable_receipts(campaign, tmp_path, capsys):
    path = tmp_path / "records"
    command = ["--smoke", "--output-dir", str(path)]
    assert campaign.main(command) == 0
    records = {r["kind"]: r for r in map(json.loads, capsys.readouterr().out.splitlines())}
    summary = records["summary"]
    assert summary["valid_campaign"] and summary["maximum"] == 4
    assert (summary["attaining_anchored_pairs"], summary["attaining_pairs"]) == (8, 36)
    assert records["images"]["surviving_anchored_histogram"] == {"2": 14, "3": 28, "4": 8}
    assert records["controls"]["partial"]["verdict"] == "unresolved"
    assert records["controls"]["altered_evidence"] == "invalid_record"
    for artifact in [records[k]["artifact"] for k in ("protocol", "screen", "coverage", "optimum")] + [
            records["optimum"]["selected"]]:
        data = (path / artifact["file"]).read_bytes()
        assert len(data) == artifact["bytes"] and sha256(data).hexdigest() == artifact["sha256"]
    assert json.loads((path / "selected.json").read_bytes())["orders"] == [6]
    with pytest.raises(SystemExit):
        campaign.main(command)


def test_unit_images_preserve_dimension_and_reject_changed_affine_rank(campaign):
    spec = CyclicRateSpec(7, 3, 3, 6)
    screen = screen_cyclic_rate(spec, target=2)
    group, = screen["groups"]
    domain = CyclicDivisorSpec.from_dict(group["representative"])
    assessment = evaluate_domain_coverage(domain)
    images = campaign.verify_images(spec, screen, {0: assessment})
    assert images["survivors_by_dimension_and_distance"] == [
        {"k": 6, "distance": 2, "anchored": 18, "total": 98}]
    assessment["cover"]["groups"][0]["maps"][1][0] = 0
    with pytest.raises(ValueError, match="target rank"):
        campaign.verify_images(spec, screen, {0: assessment})
