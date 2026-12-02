from copy import deepcopy
from dataclasses import replace

import pytest

from qeclang.experiments.checked_study import CheckedStudyConfig, run_checked_study
from qeclang.experiments.contender_policy import check_contender_policy
from qeclang.experiments.refinement_decision import ContenderLimits, compare_study_contenders


@pytest.fixture(scope="module")
def comparison(tmp_path_factory):
    path = tmp_path_factory.mktemp("history") / "trial.sqlite"
    run_checked_study(path, CheckedStudyConfig(13, 2, seed=104729, strategy="mutate"), target_trials=3)
    policy = ContenderLimits()
    receipt = compare_study_contenders(path, 0, 2, limits=policy)
    assert receipt["decision"] == "challenger_better"
    return path, receipt, policy


def test_policy_admits_complete_and_capped_attempts(comparison):
    path, receipt, limits = comparison
    check_contender_policy(receipt, limits)
    for policy in (replace(limits, max_calls=1), replace(limits, max_exclusion_steps=3),
                   replace(limits, max_calls=0), replace(limits, max_input_bytes=1),
                   replace(limits, assessment=replace(limits.assessment, max_exclusion_bits=0))):
        row = compare_study_contenders(path, 0, 2, limits=policy)
        check_contender_policy(row, policy)


@pytest.mark.parametrize("change", [
    lambda r: r["attempts"].reverse(),
    lambda r: r["attempts"].pop(),
    lambda r: r["usage"].update(exclusion_steps=0),
    lambda r: r["attempts"][1].update(allowance=r["attempts"][0]["allowance"]),
    lambda r: r["attempts"][0]["refinement"]["attempts"][0].update(through=2),
    lambda r: r["attempts"][0]["refinement"]["attempts"][0].update(steps=0),
    lambda r: r["attempts"][0]["refinement"]["attempts"][0].update(record_id="0"*64),
    lambda r: r["attempts"][0]["refinement"]["limits"].update(exclusion_method="syndrome_classes"),
    lambda r: r["attempts"][1]["refinement"]["limits"]["inspection"].update(max_certificates=10000),
    lambda r: r["attempts"][0]["refinement"]["run"]["ledger"]["limits"].update(max_basis_bits=100),
])
def test_policy_rejects_inconsistent_scheduling_and_resource_claims(comparison, change):
    _, receipt, limits = comparison
    row = deepcopy(receipt)
    change(row)
    with pytest.raises(ValueError):
        check_contender_policy(row, limits)
