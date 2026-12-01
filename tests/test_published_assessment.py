from copy import deepcopy
from dataclasses import replace
import json

from qeclang.analysis.certificate_io import certificate_record, presentation_fingerprint
from qeclang.analysis.certificates import certify_css_logical
from qeclang.catalog.published_bb import bb_case
from qeclang.cli import main
from qeclang.constructions import steane
from qeclang.experiments import published_bb
from qeclang.experiments.assessment import AssessmentLimits, assess_css
from qeclang.io import to_dict


def _uppers(code):
    return {s: certificate_record(code, certify_css_logical(code, s, 7)) for s in ('x', 'z')}


def test_supplied_region_witnesses_skip_basis_and_remain_bound(monkeypatch):
    import qeclang.experiments.assessment as module
    def forbidden(*args, **kwargs):
        raise AssertionError('supplied certificates must bypass basis preparation')
    monkeypatch.setattr(module, 'initial_uppers', forbidden)
    c = steane()
    upper = _uppers(c)
    limits = AssessmentLimits(max_basis_bits=0)
    exact = assess_css(c, limits=limits, upper_witnesses=upper)
    assert exact['pauli']['upper_bound'] == exact['pauli']['lower_bound'] == 3
    assert exact['upper_source'] == 'supplied_certificates' and exact['work']['basis_proxy_bits'] == 0
    upper['x']['certificate']['dual'] = '0x0'
    assert exact['sectors']['x']['upper_witness']['certificate']['dual'] != '0x0'
    invalid = assess_css(c, limits=limits, upper_witnesses=upper)
    assert invalid['rank_x'] == 3 and invalid['pauli'] is None and invalid['status'] == 'partial'
    partial = assess_css(c, limits=limits, upper_witnesses={'z': upper['z']})
    assert partial['status'] == 'partial' and partial['pauli'] is None
    assert partial['sectors']['z']['interval']['lower_bound'] == 3
    assert partial['sectors']['x']['interval'] is None
    assert not assess_css(c, limits=limits, upper_witnesses={})['program']


def test_the_72_qubit_code_has_an_independently_checked_global_distance_of_six():
    row = published_bb.audit_published_bb('bb_72')
    assert row['status'] == 'checked' and row['convention']['status'] == 'verified'
    assert row['comparison'] == {'parameters': 'confirmed', 'distance': 'confirmed'}
    assert row['seed_locality']['max_check_weight'] == row['seed_locality']['max_qubit_degree'] == 6
    assessment = row['assessment']
    assert (assessment['n'], assessment['k'], assessment['rank_x'], assessment['rank_z']) == (72, 12, 30, 30)
    for sector in ('x', 'z'):
        region = row['regions'][sector]
        assert region['status'] == 'completed' and region['candidates_classified'] == 4095
        assert region['regional_minimum'] == region['upper_bound'] == 6
        assert assessment['sectors'][sector]['interval']['lower_bound'] == 6
    assert assessment['pauli']['status'] == 'exact' and assessment['pauli']['upper_bound'] == 6
    assert assessment['inspection']['status'] == 'checked' and assessment['work']['basis_proxy_bits'] == 0


def test_publication_metadata_cannot_supply_missing_evidence(monkeypatch):
    original = bb_case('bb_72')
    monkeypatch.setattr(published_bb, 'bb_case', lambda _: replace(original, reported_distance=2, reported_k=13))
    limits = replace(published_bb.BB_ASSESSMENT_LIMITS, exclusion_through=2)
    row = published_bb.audit_published_bb('bb_72', limits=limits)
    assert row['assessment']['pauli']['lower_bound'] == 3 and row['assessment']['k'] == 12
    assert row['comparison'] == {'parameters': 'contradiction', 'distance': 'contradiction'}
    assert row['status'] == 'contradiction'
    refused = published_bb.audit_published_bb('bb_72', limits=limits,
                    region_limits=replace(published_bb.BB_REGION_LIMITS, max_candidates=0))
    assert refused['assessment']['k'] == 12 and refused['assessment']['pauli'] is None
    assert refused['comparison']['distance'] == 'unresolved'
    before_proofs = published_bb.audit_published_bb('bb_72', max_convention_steps=0)
    assert before_proofs['convention']['status'] == 'budget_exhausted' and not before_proofs['regions']


def test_upper_only_source_claim_requires_an_inequality():
    case = bb_case('bb_360')
    check = published_bb.compare_published_distance
    assert check(case, None) == 'unresolved'
    assert check(case, {'lower_bound': 5, 'upper_bound': 20}) == 'supports_reported_upper'
    assert check(case, {'lower_bound': 5, 'upper_bound': 30}) == 'compatible_upper_bound'
    assert check(case, {'lower_bound': 25, 'upper_bound': 28}) == 'contradiction'


def test_checked_prefix_keeps_the_valid_interval_and_reports_incomplete_work():
    defaults = published_bb.BB_ASSESSMENT_LIMITS
    policy = replace(defaults, exclusion_through=1,
                     execution=replace(defaults.execution, max_exclusion_verify_steps=0))
    row = published_bb.audit_published_bb('bb_72', limits=policy)
    assert row['status'] == 'partial' and row['reason']
    assert row['assessment']['inspection']['status'] == 'checked_prefix'
    assert row['assessment']['pauli']['lower_bound'] == 1


def test_catalog_export_and_general_region_cli(tmp_path, capsys):
    def invoke(*args, expected=0):
        assert main([str(arg) for arg in args]) == expected
        return json.loads(capsys.readouterr().out)
    assert len(invoke('catalog', 'bb', 'list')['cases']) == 7
    manifest = invoke('catalog', 'bb', 'show', 'bb_144', '--format', 'construction')
    assert manifest['orders'] == [12, 6]
    assert invoke('catalog', 'bb', 'show', 'bb_756', '--format', 'code', expected=2)['status'] == 'budget_exhausted'
    assert invoke('catalog', 'bb', 'audit', 'bb_72', '--max-axis', '10', expected=2)['assessment'] is None
    raw = deepcopy(to_dict(steane()))
    code = tmp_path / 'steane.json'
    code.write_text(json.dumps(raw))
    sites = tmp_path / 'sites.json'
    sites.write_text('[0, 1, 2]')
    witness = invoke('region', code, sites, '--sector', 'x', '--emit-witness')
    assert witness['source'] == presentation_fingerprint(steane()) and witness['claim']['distance_upper_bound'] == 3
    uppers = {}
    for s in ('x', 'z'):
        uppers[s] = tmp_path / (s + '.json')
        uppers[s].write_text(json.dumps(invoke('region', code, sites, '--sector', s, '--emit-witness')))
    assessment = invoke('assess', code, '--x-upper', uppers['x'], '--z-upper', uppers['z'], '--max-basis-bits', '0')
    assert assessment['status'] == 'exact' and assessment['pauli']['upper_bound'] == 3
    partial = invoke('assess', code, '--x-upper', uppers['x'], expected=2)
    assert partial['status'] == 'partial' and partial['sectors']['x']['interval'] and partial['pauli'] is None
    assert invoke('region', code, sites, '--sector', 'x', '--max-axis', '0', expected=2)['status'] == 'budget_exhausted'
