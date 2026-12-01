"""Small bounded comparison index for positive binary CSS codes in fixed coordinates."""
from dataclasses import asdict, dataclass, replace
import re

from qeclang.algebra.binary import nonnegative_integer
from qeclang.analysis.certificate_io import presentation_fingerprint
from qeclang.codes import CSSCode, same_css_presentation
from qeclang.constructions.records import digest
from qeclang.transforms import permute_qubits
from qeclang.workflow.relations import check_relation, RelationError
from qeclang.workflow.row_equivalence import row_maps, verify_row_equivalence
from .permutation import PermutationLimits, find_css_permutation


class LookupLimitExceeded(ValueError):
    """The requested comparison or index exceeds caller policy."""


@dataclass(frozen=True)
class LookupLimits:
    max_cases: int = 128
    max_axis: int = 256
    max_matrix_bits: int = 1_000_000
    max_map_bits: int = 1_000_000
    max_map_attempts: int = 16

    def __post_init__(self):
        for name, value in vars(self).items():
            nonnegative_integer(value, name)


def _check(code, limits):
    if not isinstance(code, CSSCode):
        raise TypeError('fixed-coordinate lookup requires positive binary packed CSSCode')
    n, mx, mz = code.n, code.hx.nrows, code.hz.nrows
    if max(n, mx, mz) > limits.max_axis or (mx+mz)*n + mx*mz > limits.max_matrix_bits:
        raise LookupLimitExceeded('lookup input exceeds matrix or axis budget')


def _row_identity(code):
    hx, hz = code.hx.row_basis(), code.hz.row_basis()
    key = digest({'scheme': 'qeclang.fixed_css_rowspace.v1', 'n': code.n,
                  'x_rref_rows': [hex(v) for v in hx.rows], 'z_rref_rows': [hex(v) for v in hz.rows]})
    return key, code.n-hx.nrows-hz.nrows


@dataclass(frozen=True)
class _Entry:
    identifier: str
    code: CSSCode
    presentation: str
    row_identity: str
    k: int


@dataclass(frozen=True, init=False)
class ReferenceIndex:
    """An in-memory snapshot; all references and maps retain check and sector order.

    Lookup covers identity coordinates or exactly one supplied site permutation.
    Recognition searches unknown site permutations under a shared node budget.
    The row-space digest screens candidates. Positive equivalence reports require
    actual comparison of supports or checked two-way generator maps. Separate
    budgets bound the number and packed workspace of map derivations.
    """
    _entries: tuple[_Entry, ...]
    limits: LookupLimits
    snapshot: str

    def __init__(self, entries, *, limits=LookupLimits()):
        if not isinstance(limits, LookupLimits):
            raise TypeError('limits must be LookupLimits')
        cases, used = [], set()
        for identifier, code in entries:
            if len(cases) == limits.max_cases:
                raise LookupLimitExceeded('snapshot exceeds max_cases')
            if type(identifier) is not str or not 1 <= len(identifier) <= 128 or identifier in used:
                raise ValueError('reference IDs must be unique nonempty bounded strings')
            _check(code, limits)
            key, k = _row_identity(code)
            used.add(identifier)
            cases.append(_Entry(identifier, code, presentation_fingerprint(code), key, k))
        ordered = tuple(sorted(cases, key=lambda entry: entry.identifier))
        object.__setattr__(self, '_entries', ordered)
        object.__setattr__(self, 'limits', limits)
        object.__setattr__(self, 'snapshot', digest({'schema': 'qeclang.reference_index.v1',
                            'entries': [[e.identifier, e.presentation] for e in ordered]}))

    def lookup(self, query, *, permutation=None):
        _check(query, self.limits)
        if permutation is None:
            comparison = query
        else:
            if type(permutation) not in (list, tuple) or len(permutation) != query.n:
                raise ValueError('permutation must list each query site')
            permutation = list(permutation)
            comparison = permute_qubits(query, permutation)
            check_relation('css.permute', query, comparison, {'permutation': permutation})
        key, k = _row_identity(comparison)
        matches, parameters, unresolved = [], [], []
        attempts = 0
        for entry in self._entries:
            if comparison.n != entry.code.n or k != entry.k:
                continue
            if key != entry.row_identity:
                parameters.append(entry.identifier)
                continue
            if same_css_presentation(comparison, entry.code):
                kind = 'identical_ordered_checks'
                maps = None
            else:
                if attempts >= self.limits.max_map_attempts:
                    unresolved.append({'id': entry.identifier, 'reason': 'map attempt budget'})
                    continue
                attempts += 1
                try:
                    maps = row_maps(comparison, entry.code, max_bits=self.limits.max_map_bits,
                                    max_axis=self.limits.max_axis)
                except RelationError as error:
                    # A screen match alone never establishes equivalence.
                    unresolved.append({'id': entry.identifier, 'reason': str(error)})
                    continue
                verify_row_equivalence(comparison, entry.code, maps)
                kind = 'verified_generator_spaces'
            matches.append({'id': entry.identifier, 'relation': kind, 'target': entry.presentation,
                            'maps': maps})
        return {'schema': 'qeclang.reference_lookup.v1', 'snapshot': self.snapshot,
                'query': presentation_fingerprint(query), 'comparison': presentation_fingerprint(comparison),
                'n': comparison.n, 'k': k, 'row_space_key': key, 'permutation': permutation,
                'scope': 'positive_binary_css_fixed_sites' if permutation is None else 'one_supplied_qubit_permutation',
                'status': 'matched' if matches else 'unresolved' if unresolved else 'no_match_in_scope',
                'complete_in_scope': not unresolved,
                'matches': matches, 'parameter_matches_only': parameters, 'unresolved': unresolved,
                'limits': asdict(self.limits), 'map_attempts': attempts, 'references': len(self._entries)}

    def recognize(self, query, *, limits=PermutationLimits()):
        """Search equal-length references in ID order under shared work limits.

        Each comparison retains the pair search result. An unresolved candidate
        leaves coverage incomplete even if a different candidate already matched.
        """
        if not isinstance(limits, PermutationLimits):
            raise TypeError('limits must be PermutationLimits')
        _check(query, self.limits)
        comparisons = []
        nodes = steps = 0
        for entry in self._entries:
            if entry.code.n != query.n:
                continue
            remaining = replace(limits, max_nodes=limits.max_nodes - nodes,
                                max_steps=limits.max_steps - steps)
            result = find_css_permutation(query, entry.code, limits=remaining)
            nodes += result['nodes']
            steps += result['steps']
            comparisons.append({'id': entry.identifier, 'target': entry.presentation, 'result': result})
        outcomes = {row['result']['status'] for row in comparisons}
        complete = 'unresolved' not in outcomes
        status = 'matched' if 'verified' in outcomes else 'no_match_in_scope' if complete else 'unresolved'
        return {'schema': 'qeclang.reference_recognition.v1', 'snapshot': self.snapshot,
                'scope': 'positive_binary_css_sector_preserving_qubit_permutations',
                'query': presentation_fingerprint(query), 'n': query.n,
                'references': len(self._entries), 'comparisons': comparisons,
                'limits': asdict(limits), 'nodes_used': nodes, 'steps_used': steps,
                'status': status, 'complete_in_scope': complete}


def default_index(*, limits=LookupLimits()):
    from .references import build_reference, reference_cases
    descriptors = reference_cases()
    if len(descriptors) > limits.max_cases:
        raise LookupLimitExceeded('reference corpus exceeds max_cases')
    for case in descriptors:
        n, mx, mz = case.expected_n, case.x_checks, case.z_checks
        if max(n, mx, mz) > limits.max_axis or (mx+mz)*n + mx*mz > limits.max_matrix_bits:
            raise LookupLimitExceeded('reference snapshot exceeds matrix or axis budget')
    return ReferenceIndex(((case.id, build_reference(case.id, max_qubits=limits.max_axis,
                max_checks=2*limits.max_axis, max_bits=limits.max_matrix_bits)) for case in descriptors), limits=limits)


def select_recognized_pair(recognition, identifier, *, max_cases=128):
    """Select one reported match by ID from an admitted catalog recognition.

    This checks how the pair is attached to the catalog result. A consumer
    using the relation must check both endpoints and the actual map equations.
    """
    maximum = nonnegative_integer(max_cases, 'max_cases')
    if type(identifier) is not str or not 1 <= len(identifier) <= 128:
        raise ValueError('selection requires a bounded nonempty reference ID')
    if (type(recognition) is not dict or recognition.get('schema') != 'qeclang.reference_recognition.v1'
            or recognition.get('status') != 'matched' or type(recognition.get('comparisons')) is not list):
        raise ValueError('expected a catalog recognition reporting a match')
    rows = recognition['comparisons']
    if len(rows) > maximum:
        raise LookupLimitExceeded('catalog selection exceeds max_cases')
    selected = [row for row in rows if type(row) is dict and row.get('id') == identifier]
    if len(selected) != 1:
        raise ValueError('reference ID must identify exactly one comparison')
    row = selected[0]
    pair = row.get('result')
    if (type(pair) is not dict or pair.get('schema') != 'qeclang.css_permutation.v1'
            or pair.get('status') != 'verified'
            or any(type(pair.get(key)) is not str or not re.fullmatch('[0-9a-f]{64}', pair[key])
                   for key in ('source', 'target'))
            or pair.get('source') != recognition.get('query')
            or pair.get('target') != row.get('target')):
        raise ValueError('selected comparison must contain a verified pair bound to both catalog endpoints')
    return pair
