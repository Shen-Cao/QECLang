from importlib import import_module
import json
from pathlib import Path
from shutil import copytree
import subprocess
import sys

import pytest


SCRIPTS = Path(__file__).resolve().parents[1]/"scripts"


@pytest.fixture(scope="module")
def study(tmp_path_factory):
    pytest.importorskip("scipy.optimize")
    with pytest.MonkeyPatch.context() as patch:
        patch.syspath_prepend(str(SCRIPTS))
        build = import_module("branch_study.separation")
        check = import_module("branch_study.check_separation")
        folder = tmp_path_factory.mktemp("prices")/"separation"
        report = build.generate(folder)
        assert report["status"] == "verified", report
        return folder, report, check


def test_independent_interpreter_verifies_all_three_separations(study):
    folder, report, _ = study
    result = subprocess.run([sys.executable, "-I", "-S", str(SCRIPTS/"branch_study/check_separation.py"),
                             str(folder)], capture_output=True, text=True, timeout=30, check=True)
    independent = json.loads(result.stdout)
    assert independent["status"] == "verified" and report["cases"] == independent["cases"]
    assert [(c["index"], c["component"]) for c in report["cases"]] == [(108, "x"), (1379, "x"), (1544, "z")]
    for case in report["cases"]:
        assert case["site_total"] <= 7 * case["minimum_load"]
        assert case["row_total"] > 7 * case["maximum_load"]
        assert case["triples"] > 0 and case["minimum_weight"] == 9
        v = int(case["syndrome"], 16).bit_count()
        assert case["covered_equations"] == v*(64-v)


@pytest.mark.parametrize("part,change", [
    ("obstruction", lambda r: r.update(charges=[0]*126)),
    ("obstruction", lambda r: r.update(charges=[1]*126)),
    ("obstruction", lambda r: r.update(capacity=True)),
    ("obstruction", lambda r: r.update(correction="0x0")),
    ("minimum", lambda r: r.update(combinations=[[0, 0, 1]])),
    ("minimum", lambda r: r["proof"].update(prices=[0]*len(r["proof"]["prices"]))),
    ("minimum", lambda r: r["proof"].update(capacity=r["proof"]["capacity"]+1)),
    ("minimum", lambda r: r["proof"].update(parity_rows=[0])),
    ("minimum", lambda r: r["proof"].update(syndrome="0x0")),
])
def test_each_half_bound_to_the_same_problem(study, tmp_path, part, change):
    original, _, check = study
    folder = copytree(original, tmp_path/"altered")
    path = folder/f"108-{part}.json"
    record = json.loads(path.read_bytes())
    change(record)
    path.write_text(json.dumps(record))
    with pytest.raises(ValueError):
        check.verify(folder)


@pytest.mark.parametrize("bad", [b'{"schema":"a","schema":"b"}', b" "*65537, b"[]"])
def test_isolated_reader_rejects_unbounded_or_ambiguous_input(study, tmp_path, bad):
    original, _, check = study
    folder = copytree(original, tmp_path/"altered")
    (folder/"108-obstruction.json").write_bytes(bad)
    with pytest.raises(ValueError):
        check.verify(folder)
