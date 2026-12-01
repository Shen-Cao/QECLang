"""Read one saved scalar cyclic trial in a consistent SQLite snapshot."""
from contextlib import closing

from qeclang.constructions.records import digest
from qeclang.workflow.json_input import JSONLimits, JSONLimitExceeded, loads_json
from .study_evaluation import StudyConfig
from .study_storage import SCHEMA, connect

_META = ('schema', 'config', 'provenance', 'config_fingerprint', 'evaluation_fingerprint')
_FROM = 'FROM trials t LEFT JOIN evaluations e ON e.cache_key=t.cache_key WHERE t.trial=?'
_COLUMNS = ('t.cache_key', 'e.construction_fingerprint', 'e.evaluation_fingerprint',
            't.proposal_json', 'e.construction_json')


class StudyTrialNotFound(KeyError):
    """No trial with the requested index exists in the read snapshot."""


def read_trial(path, trial, *, max_bytes):
    """Read bounded JSON cells for one trial, including its historical configuration.

    Byte limits apply to selected cells. SQLite pages, indices, and connection
    bookkeeping are outside this count. No proposal generation or evaluation runs.
    """
    return _read(path, trial, max_bytes, include_evaluation=True)


def read_trial_seed(path, trial, *, max_bytes):
    """Read the bound construction and proposal without fetching its evaluation JSON."""
    origin, _ = _read(path, trial, max_bytes, include_evaluation=False)
    return origin


def _read(path, trial, max_bytes, *, include_evaluation):
    if type(trial) is not int or not 0 <= trial < 2**63:
        raise ValueError('trial must be a nonnegative SQLite integer')
    policy = JSONLimits(max_bytes=max_bytes, max_integer_bits=4096)
    placeholders = ','.join('?' for _ in _META)
    meta_from = f'FROM metadata WHERE key IN ({placeholders}) LIMIT 6'
    columns = _COLUMNS + (('e.evaluation_json',) if include_evaluation else ())
    with closing(connect(path, readonly=True)) as db:
        db.execute('BEGIN')
        tables = db.execute("""SELECT name FROM main.sqlite_master WHERE type='table'
            AND upper(substr(ltrim(sql),1,12))='CREATE TABLE'
            AND name IN ('metadata','trials','evaluations')""").fetchall()
        if len(tables) != 3:
            raise ValueError('study snapshot requires physical metadata, trials and evaluations tables')
        cells = db.execute('SELECT key,length(CAST(value AS BLOB)) ' + meta_from, _META).fetchall()
        sizes = dict(cells)
        if len(cells) != len(_META) or set(sizes) != set(_META) or any(type(s) is not int for s in sizes.values()):
            raise ValueError('study metadata must contain each required key exactly once')
        lengths = ','.join(f'length(CAST({column} AS BLOB))' for column in columns)
        selected = db.execute(f'SELECT {lengths} {_FROM} LIMIT 2', (trial,)).fetchall()
        if not selected:
            raise StudyTrialNotFound(f'study trial {trial} was not found')
        if len(selected) != 1 or any(value is None for value in selected[0]):
            raise ValueError('trial must bind one complete evaluation')
        total = sum(sizes.values()) + sum(selected[0])
        if total > max_bytes:
            raise JSONLimitExceeded('saved trial and metadata exceed max_input_bytes')
        meta = {key: loads_json(value, limits=policy)
                for key, value in db.execute('SELECT key,value ' + meta_from, _META)}
        fields = ','.join(columns)
        cache, fingerprint, evaluation_key, proposal, construction, *extra = db.execute(
            f'SELECT {fields} {_FROM}', (trial,)).fetchone()
    proposal, construction = (loads_json(raw, limits=policy) for raw in (proposal, construction))
    evaluation = loads_json(extra[0], limits=policy) if include_evaluation else None
    if meta['schema'] != SCHEMA or type(meta['config']) is not dict or type(meta['provenance']) is not dict:
        raise ValueError('unsupported study metadata')
    if not {'lift', 'terms'} <= meta['config'].keys():
        raise ValueError('study configuration must identify its cyclic lift and term count')
    config = StudyConfig(**meta['config'])
    evaluation_config = {key: value for key, value in config.evaluation_config().items() if key in meta['config']}
    if (digest(meta['config']) != meta['config_fingerprint']
            or evaluation_key != meta['evaluation_fingerprint']
            or digest({'evaluation': evaluation_config, 'provenance': meta['provenance']}) != evaluation_key
            or digest(construction) != fingerprint
            or digest({'construction': fingerprint, 'evaluation': evaluation_key}) != cache):
        raise ValueError('saved trial fingerprints do not match their inputs')
    if include_evaluation:
        if (type(evaluation) is not dict or type(evaluation.get('parameters')) is not dict
                or evaluation['parameters'].get('construction_fingerprint') != fingerprint):
            raise ValueError('reported evaluation belongs to a different construction')
        if evaluation['parameters'].get('method') != config.backend:
            raise ValueError('reported parameter method differs from the saved evaluation configuration')
    if type(construction) is not dict or construction.get('orders') != [config.lift] or type(proposal) is not dict:
        raise ValueError('expected a saved scalar cyclic proposal')
    for side in ('a', 'b'):
        support = proposal.get(side + '_support')
        if (type(support) is not list or len(support) != config.terms
                or any(type(i) is not int or not 0 <= i < config.lift for i in support)
                or support != sorted(set(support))
                or construction.get(side) != {'shape': [1, 1], 'entries': [[[[i] for i in support]]]}):
            raise ValueError('proposal supports do not reproduce the saved scalar seed')
    origin = {'study_schema': meta['schema'], 'config': meta['config'], 'provenance': meta['provenance'],
              'config_fingerprint': meta['config_fingerprint'], 'cache_key': cache,
              'evaluation_fingerprint': evaluation_key, 'construction_fingerprint': fingerprint,
              'construction': construction, 'proposal': proposal, 'selected_bytes': total}
    return origin, evaluation
