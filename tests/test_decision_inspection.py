from copy import deepcopy
from dataclasses import replace
import json

import pytest

from qeclang.cli import main
from qeclang.experiments.checked_study import CheckedStudyConfig, run_checked_study
from qeclang.experiments.decision_inspection import inspect_contender_decision
from qeclang.experiments.refinement_decision import ContenderLimits, compare_study_contenders


@pytest.fixture(scope='module')
def decisions(tmp_path_factory):
    path = tmp_path_factory.mktemp('refinement') / 'study.sqlite'
    run_checked_study(path, CheckedStudyConfig(13, 2, seed=104729, strategy='mutate',
                      identity='affine', restart_interval=5, max_evaluations=6), target_trials=10)
    return path, compare_study_contenders(path, 0, 2), compare_study_contenders(path, 0, 2,
                                                                                limits=ContenderLimits(max_calls=1))


def test_offline_reader_reproduces_the_order_and_the_inconclusive_prefix(decisions, monkeypatch):
    import qeclang.experiments.score_refinement as refiner
    import qeclang.experiments.refinement_subjects as subjects
    def forbidden(*args, **kwargs):
        raise AssertionError('read-only decision inspection invoked the producer or accessed SQLite')
    monkeypatch.setattr(refiner, '_produce', forbidden)
    monkeypatch.setattr(subjects.storage, 'snapshot', forbidden)
    for row, decision in zip(decisions[1:], ('challenger_better', 'unresolved')):
        checked = inspect_contender_decision(row)
        assert checked['reader_status'] == 'checked' and checked['decision'] == decision
        assert checked['intervals']['challenger']['lower_bound'] == 5
        assert checked['intervals']['incumbent']['upper_bound'] == (4 if decision == 'challenger_better' else 5)


@pytest.mark.parametrize('change', [
    lambda row: row.update(decision='challenger_better'),
    lambda row: row['subjects']['incumbent']['final'].update(upper_bound=4, status='exact'),
    lambda row: row['subjects']['challenger'].update(representative_fingerprint='0'*64),
    lambda row: row['subjects']['challenger'].update(evidence_origin='baseline'),
    lambda row: row['attempts'][0].update(arm='incumbent'),
    lambda row: row['attempts'][0].update(threshold=3),
    lambda row: row['attempts'].append(row['attempts'][0]),
])
def test_offline_reader_rejects_changed_labels_sources_and_proof_links(decisions, change):
    row = deepcopy(decisions[2])
    change(row)
    review = inspect_contender_decision(row)
    assert review['reader_status'] == 'invalid_record' and review['intervals'] is None


def test_offline_reader_limits_are_independent_of_recorded_budgets(decisions):
    row = decisions[1]
    for policy in (ContenderLimits(max_calls=0), ContenderLimits(max_input_bytes=64),
                   ContenderLimits(max_lift_comparison_units=0),
                   replace(ContenderLimits(), max_proposal_sites=0)):
        review = inspect_contender_decision(row, limits=policy)
        assert review['reader_status'] == 'budget_exhausted' and review['decision'] is None


def test_cli_emits_an_offline_checkable_decision(decisions, tmp_path, capsys):
    source = decisions[0]
    args = ['checked-study', 'decide', str(source), '--incumbent', '0', '--challenger', '2']
    assert main(args) == 0
    path = tmp_path / 'decision.json'
    path.write_text(capsys.readouterr().out)
    assert main(['checked-study', 'inspect-decision', str(path)]) == 0
    assert json.loads(capsys.readouterr().out)['decision'] == 'challenger_better'
    assert main(args + ['--max-calls', '0']) == 2
    row = json.loads(capsys.readouterr().out)
    assert row['decision'] == 'unresolved' and row['usage']['exclusion_steps'] == 0
    assert main(['checked-study', 'inspect-decision', str(path), '--max-input-bytes', '100']) == 2
    assert json.loads(capsys.readouterr().out)['status'] == 'budget_exhausted'
