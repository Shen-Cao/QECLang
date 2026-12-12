from copy import deepcopy
from importlib import import_module
import json
from pathlib import Path

import pytest

from qeclang.analysis.certificates import LogicalWitness, verify_css_logical


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    with pytest.MonkeyPatch.context() as patch:
        patch.syspath_prepend(str(Path(__file__).parents[1] / "scripts"))
        reader = import_module("inspect_order63_decoding")
        folder = tmp_path_factory.mktemp("decoding")
        path, trials = folder/"study.jsonl", folder/"raw"
        with path.open("w") as stream:
            patch.setattr("sys.stdout", stream)
            assert reader.study.main(["--smoke", "--output-dir", str(trials)]) == 0
    return reader, path, trials


def test_diagnostics_reproduce_failures_and_split_physical_weights(run):
    reader, path, trials = run
    report = reader.inspect(path, trials, smoke=True, replay_all=True)
    assert reader.inspect(path, trials, smoke=True)["comparisons"] == report["comparisons"]
    assert report["identity_trials_checked"] == 16
    codes = {"source": reader.study.presentation(reader.study.SOURCE, 28)[0],
             "target": reader.study.presentation(reader.study.TARGET, 30)[0]}
    observed = 0
    for record in report["comparisons"]:
        for arm, data in record["diagnostics"].items():
            assert data["both_bp"]["trials"] + data["any_osd"]["trials"] == 8
            assert data["inside_site_radius"]["trials"] <= data["inside_both_sector_radii"]["trials"]
            assert sum(v["trials"] for v in data["by_site_weight"].values()) == 8
            failures = record["statistics"][arm]["failures"]
            assert data["both_bp"]["failures"] + data["any_osd"]["failures"] == failures
            if failures:
                observed += 1
                example = data["lightest_observed_failure"]
                assert example["site_weight"] == min(int(w) for w, v in data["by_site_weight"].items()
                                                     if v["failures"])
                proof = example["logical_witness"]
                witness = LogicalWitness(proof["sector"], int(proof["operator"], 16),
                                         int(proof["dual"], 16), proof["weight"])
                assert verify_css_logical(codes[arm], witness)
    assert observed


def test_changed_design_inference_and_filenames_refused(run, tmp_path):
    reader, original, folder = run
    rows = [json.loads(line) for line in original.read_text().splitlines()]
    bad = tmp_path/"broken.jsonl"
    for alter in (lambda r: r[0].update(confidence=.95),
                  lambda r: r[-1].update(effects_target_minus_source=[]),
                  lambda r: r[2]["result"]["statistics"]["joint_counts"].update(n00=99),
                  lambda r: r[3]["transcript"].update(file="../outside.jsonl"),
                  lambda r: r[3].update(seed=0), lambda r: r.pop(), lambda r: r.append({})):
        mutated = deepcopy(rows)
        alter(mutated)
        bad.write_text("".join(json.dumps(item, sort_keys=True)+"\n" for item in mutated))
        with pytest.raises(ValueError):
            reader.inspect(bad, folder, smoke=True)
    with pytest.raises(ValueError, match="design"):
        reader.inspect(original, folder)


def test_full_replay_rejects_inconsistent_decoder_record(run, monkeypatch):
    reader, path, folder = run
    from order63_decoding.diagnostics import CSSBPDecoder

    def reject(*args):
        raise ArithmeticError("witnessed re-decoding")

    monkeypatch.setattr(CSSBPDecoder, "decode", reject)
    with pytest.raises(ArithmeticError, match="re-decoding"):
        reader.inspect(path, folder, smoke=True, replay_all=True)
