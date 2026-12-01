import importlib.util
import json
from pathlib import Path
import sys


def test_failed_matches_are_emitted_and_make_campaign_exit_nonzero(monkeypatch, capsys):
    script = Path(__file__).parents[1] / 'scripts' / 'benchmark_css_permutation.py'
    spec = importlib.util.spec_from_file_location('permutation_benchmark', script)
    benchmark = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(benchmark)
    real_search = benchmark.find_css_permutation

    def corrupt_map(source, target, *, limits):
        result = real_search(source, target, limits=limits)
        if result['status'] == 'verified':
            result['maps'] = {}
        return result

    monkeypatch.setattr(benchmark, 'find_css_permutation', corrupt_map)
    monkeypatch.setattr(sys, 'argv', [str(script), '--cases', 'steane', '--seeds', '7',
                                      '--repeats', '1', '--warmups', '0'])
    assert benchmark.main() == 2
    *observations, summary = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert summary['positive_pairs'] == 1 and summary['permutation_positive_matches'] == 0
    assert summary['failed_observations'] >= 1 and not summary['valid_campaign']
    assert observations[0]['result']['status'] == 'verified'
    assert any(not check['valid'] and check['reason'] for check in observations[0]['checks'])
