import json

from qeclang.cli import main


def test_saved_feedback_changes_the_next_cli_proposal(tmp_path, capsys):
    db = str(tmp_path / "live.sqlite")
    common = ["feedback-study", "run", db, "--lift", "13", "--terms", "2", "--seed", "104729",
              "--pair-depth", "4", "--pair-method", "syndrome_classes", "--pair-steps", "25000",
              "--max-total-exclusion-steps", "60000"]

    def call(args, code=0):
        assert main(args) == code
        return json.loads(capsys.readouterr().out)

    assert call(common + ["--trials", "3"])["winner_trial"] == 2
    last = call(common + ["--trials", "4"])
    assert last["comparison_steps"] == 9333
    summary = call(["feedback-study", "summary", db])
    assert summary["total_exclusion_steps"] == last["assessment_steps"] + 9333
    trial = call(["feedback-study", "trial", db, "--trial", "3"])
    assert trial["trial"]["proposal"]["parent_trial"] == 2
    comparison = call(["feedback-study", "trial", db, "--trial", "2"])["event"]["receipt"]
    receipt = tmp_path / "receipt.json"
    receipt.write_text(json.dumps(comparison))
    assert call(["checked-study", "inspect-decision", str(receipt)])["decision"] == "challenger_better"
    assert call(["feedback-study", "audit", db])["status"] == "checked"
    assert call(["feedback-study", "audit", db, "--max-input-bytes", "1"], 2)["status"] == "budget_exhausted"
    assert call(["feedback-study", "trial", db, "--trial", "40"], 2)["status"] == "not_found"
    assert call(common + ["--trials", "5", "--pair-steps", "1"], 2)["status"] == "invalid_request"
