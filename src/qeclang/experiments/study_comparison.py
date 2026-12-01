"""Compare a study's finite CSS claims with evidence on the reconstructed code."""
from qeclang.analysis.certificates import LogicalWitness, verify_css_logical


def _parameter(reported, checked):
    if reported is None:
        status = 'not_reported'
    elif type(reported) is not int:
        raise ValueError('saved code parameters must be integers or null')
    elif reported < 0:
        status = 'contradiction'
    elif checked is None:
        status = 'unresolved'
    else:
        status = 'agrees' if reported == checked else 'contradiction'
    return {'reported': reported, 'checked': checked, 'status': status}


def _interval_status(reported, checked):
    if checked is None:
        return 'unresolved'
    lo, hi = reported
    left, right = checked
    if hi < left or right < lo:
        return 'contradiction'
    if (lo, hi) == (left, right):
        return 'exact_agreement' if lo == hi else 'same_interval'
    if lo <= left <= right <= hi:
        return 'checked_refinement'
    if left <= lo <= hi <= right:
        return 'reported_refinement'
    return 'overlap_only'


def _sector(code, stored, checked, sector):
    raw = stored.get('distance_' + sector)
    evidence = checked['sectors'].get(sector)
    interval = evidence.get('interval') if evidence else None
    fresh = [interval['lower_bound'], interval['upper_bound']] if interval else None
    row = {'reported': None, 'checked': fresh, 'joint_checked': None,
           'interval_relation': None, 'stored_witness': 'not_reported'}
    state = stored['distance_status']
    witnesses = stored['logical_witnesses']
    if state != 'evaluated' and sector in witnesses:
        return {**row, 'status': 'contradiction', 'stored_witness': 'unexpected'}
    if state == 'no_logicals':
        if raw is not None:
            raise ValueError('no_logicals study result contains a sector distance')
        k = checked['k']
        status = 'unresolved' if k is None else 'no_logicals' if k == 0 else 'contradiction'
        return {**row, 'status': status}
    if state != 'evaluated':
        if raw is not None:
            raise ValueError('unevaluated study sector contains a distance')
        return {**row, 'status': 'not_reported'}
    if type(raw) is not dict or raw.get('status') not in ('exact', 'weight_limit', 'budget_exhausted'):
        raise ValueError('expected a saved finite sector result')
    lo, hi = raw.get('lower_bound'), raw.get('upper_bound')
    if (type(lo) is not int or type(hi) is not int or not 1 <= lo <= hi
            or (raw['status'] == 'exact') != (lo == hi)):
        raise ValueError('invalid saved sector distance interval')
    row['reported'] = [lo, hi]
    status = _interval_status(row['reported'], fresh)
    if checked['k'] == 0 or lo > code.n:
        status = 'contradiction'
    row['interval_relation'] = status
    proof = witnesses.get(sector)
    if (type(proof) is not dict or set(proof) != {'sector', 'operator', 'dual', 'weight'}
            or type(raw.get('witness')) is not int or proof['operator'] != raw['witness']
            or proof['sector'] != sector or proof['weight'] != hi
            or not verify_css_logical(code, LogicalWitness(**proof))):
        return {**row, 'status': 'contradiction', 'stored_witness': 'invalid'}
    # The independently checked stored witness can further tighten an upper endpoint.
    lower, upper = (fresh[0], min(fresh[1], hi)) if fresh else (1, hi)
    if lower <= upper and checked['k'] != 0:
        row['joint_checked'] = [lower, upper]
        if status in ('overlap_only', 'reported_refinement', 'unresolved') and lo <= lower:
            status = 'witness_supported'
    return {**row, 'status': status, 'stored_witness': 'verified'}


def compare_study_claims(code, stored, checked):
    """Check recorded n,k,ranks and finite sector intervals, including upper witnesses.

    An overlapping interval can leave a stronger reported bound unverified.
    Mutation history, objective ranking, and reported search costs are outside
    these comparisons.
    """
    raw = stored['parameters']
    if raw.get('status') not in ('exact', 'unsupported', 'budget_exhausted'):
        raise ValueError('unknown study parameter status')
    if raw['status'] == 'exact' and any(raw.get(key) is None for key in ('n', 'k', 'rank_x', 'rank_z')):
        raise ValueError('incomplete exact study parameters')
    if stored.get('distance_status') not in ('evaluated', 'no_logicals', 'parameters_unavailable',
                                              'size_limit', 'expansion_budget_exhausted'):
        raise ValueError('unknown study distance status')
    if type(stored.get('logical_witnesses')) is not dict or set(stored['logical_witnesses']) - {'x', 'z'}:
        raise ValueError('expected a saved logical witness object with X/Z sector labels')
    parameters = {key: _parameter(raw.get(key), checked[key]) for key in ('n', 'k', 'rank_x', 'rank_z')}
    sectors = {s: _sector(code, stored, checked, s) for s in ('x', 'z')}
    issues = []
    if raw['status'] == 'exact':
        if raw['k'] + raw['rank_x'] + raw['rank_z'] != raw['n']:
            issues.append('saved n,k and check ranks violate the CSS dimension identity')
        if stored['distance_status'] == 'parameters_unavailable':
            issues.append('saved distance status conflicts with the exact parameter result')
        if (raw['k'] == 0) != (stored['distance_status'] == 'no_logicals'):
            issues.append('saved logical dimension and no_logicals status disagree')
    elif (any(raw.get(key) is not None for key in ('k', 'rank_x', 'rank_z', 'x_evidence', 'z_evidence'))
          or stored['distance_status'] != 'parameters_unavailable'):
        issues.append('refused parameter analysis contains rank evidence or claims subsequent distance work')
    outcomes = {row['status'] for row in (*parameters.values(), *sectors.values())}
    if issues or 'contradiction' in outcomes:
        status = 'contradiction'
    elif outcomes.intersection(('not_reported', 'unresolved', 'overlap_only', 'reported_refinement')):
        status = 'unresolved'
    else:
        status = 'consistent'
    return {'status': status, 'parameters': parameters, 'sectors': sectors, 'record_issues': issues}
