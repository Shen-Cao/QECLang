"""Expand a supplied scalar cyclic affine action into checked physical equations.

No action search, row solve, rank, or distance computation occurs. The returned
record is an algorithm-independent relation proposal: downstream consumers must
recheck its equations on their actual source and target presentations.
"""
from dataclasses import dataclass, field, fields

from qeclang.algebra.binary import set_bits
from qeclang.analysis.certificate_io import presentation_fingerprint
from qeclang.constructions.cyclic_affine import AffineLimits, check_cyclic_action
from qeclang.workflow.lift_relations import check_lift, comparison_units
from qeclang.workflow.row_equivalence import validate_map_supports

METRIC_SCHEMA = 'qeclang.css_metric_relation.v1'


class AffineRelationLimitExceeded(ValueError):
    """A supplied action could not be expanded within the caller's limits."""


@dataclass(frozen=True)
class AffineRelationLimits:
    """Separate symbolic, packed materialization and equation-checking budgets.

    Matrix bits reserve 16 L² for both packed codes and lowering temporaries.
    Materialization work reserves 32+32L+16L² scalar work units before lowering;
    this is a dimensional proxy, not an elapsed-time or peak-memory guarantee.
    Lift comparisons use comparison_units for both seeds; relation work reserves
    32+32L+2L(|A|+|B|) for site/map construction and exact generator comparisons.
    Bigint width, hashing and Python object overhead are outside these counters.
    Four symbolic blocks suffice for each admitted scalar lifted product.
    """
    symbolic: AffineLimits = field(default_factory=AffineLimits)
    max_axis: int = 4096
    max_matrix_bits: int = 8_000_000
    max_materialization_work: int = 1_000_000
    max_lift_comparison_units: int = 1_000_000
    max_relation_work: int = 1_000_000
    max_map_indices: int = 100_000

    def __post_init__(self):
        if not isinstance(self.symbolic, AffineLimits):
            raise TypeError('symbolic limits must be AffineLimits')
        for item in fields(self):
            if item.name == 'symbolic':
                continue
            value = getattr(self, item.name)
            if type(value) is not int or value < 0:
                raise ValueError(f'{item.name} must be a nonnegative integer')


def _bound(amount, limit, name):
    if amount > limit:
        raise AffineRelationLimitExceeded(f'affine physical expansion exceeds {name}: requires {amount}, limit {limit}')


def _maps(length, unit, shift_a, shift_b):
    result = {}
    for sector, shift in (('x', shift_a), ('z', shift_b)):
        forward, reverse = [None] * length, []
        for old in range(length):
            new = (unit*old - shift) % length
            forward[new] = [old]
            reverse.append([new])
        result[sector+'_forward'], result[sector+'_reverse'] = forward, reverse
    return result


def _check_equations(source, target, permutation, maps):
    if (source.n != target.n or len(permutation) != source.n
            or any(type(site) is not int or not 0 <= site < source.n for site in permutation)
            or len(set(permutation)) != source.n):
        raise ValueError('affine physical coordinates are not a bijection')
    validate_map_supports(maps, (source.hx.nrows, source.hz.nrows),
                          (target.hx.nrows, target.hz.nrows))
    for sector, old, new in (('x', source.hx.rows, target.hx.rows),
                              ('z', source.hz.rows, target.hz.rows)):
        # One row at a time: no permuted-code object or full product is needed.
        for index, row in enumerate(old):
            moved = sum(1 << permutation[site] for site in set_bits(row))
            destination, = maps[sector+'_reverse'][index]
            if maps[sector+'_forward'][destination] != [index] or moved != new[destination]:
                raise ValueError(f'affine {sector.upper()} generator equation failed')


def affine_metric_relation(source_lift, target_lift, action, *, limits=AffineRelationLimits()) -> dict:
    """Check A'=uA+a, B'=uB+b and expand the exact fixed-sector metric relation.

    In the repository's regular action, old→new site maps are VV:i↦ui and
    CC:i↦ui−a−b modulo L; X and Z check rows map to ur−a and us−b.
    Both lowerings are independently compared to their original seed action.
    Original row labels are retained in singleton forward/reverse coefficients.
    Invalid/unsupported actions raise ValueError; budget refusals raise
    AffineRelationLimitExceeded. No partial physical relation is returned.

    Direct packed verification needs no archive: after bounded record admission
    and matching both presentation_fingerprint values, form moved with
    transforms.permute_qubits(source, record['permutation']); independently call
    workflow.relations.check_relation('css.permute', source, moved,
    {'permutation': record['permutation']}) and
    workflow.row_equivalence.verify_row_equivalence(moved, target, record['maps']).
    Callers must bound dimensions, packed workspace and map indices before those
    operations. The archive path supplies admission and mandatory edge checks.
    """
    if not isinstance(limits, AffineRelationLimits):
        raise TypeError('limits must be AffineRelationLimits')
    checked = check_cyclic_action(source_lift, target_lift, action, limits=limits.symbolic)
    if checked['status'] == 'unresolved':
        raise AffineRelationLimitExceeded(checked['reason'])
    if checked['status'] != 'verified':
        raise ValueError(f"supplied cyclic affine action is {checked['status']}: {checked['reason']}")
    length = checked['order']
    unit, a, b = (checked['action'][name] for name in ('unit', 'shift_a', 'shift_b'))
    _bound(2*length, limits.max_axis, 'max_axis')
    _bound(16*length*length, limits.max_matrix_bits, 'max_matrix_bits')
    _bound(32+32*length+16*length*length, limits.max_materialization_work, 'max_materialization_work')
    _bound(sum(comparison_units(lift) for lift in (source_lift, target_lift)),
           limits.max_lift_comparison_units, 'max_lift_comparison_units')
    terms = len(source_lift.a.rows[0][0].terms) + len(source_lift.b.rows[0][0].terms)
    _bound(32+32*length+2*length*terms, limits.max_relation_work, 'max_relation_work')
    _bound(4*length, limits.max_map_indices, 'max_map_indices')
    source = source_lift.lower(max_bits=limits.max_matrix_bits, max_blocks=4, max_sites=limits.max_axis)
    target = target_lift.lower(max_bits=limits.max_matrix_bits, max_blocks=4, max_sites=limits.max_axis)
    check_lift(source_lift, source)
    check_lift(target_lift, target)
    permutation = [(unit*i) % length for i in range(length)]
    permutation += [length + (unit*i-a-b) % length for i in range(length)]
    maps = _maps(length, unit, a, b)
    _check_equations(source, target, permutation, maps)
    return {'schema': METRIC_SCHEMA, 'source': presentation_fingerprint(source),
            'target': presentation_fingerprint(target), 'permutation': permutation, 'maps': maps}


__all__ = ['AffineRelationLimits', 'AffineRelationLimitExceeded', 'affine_metric_relation', 'METRIC_SCHEMA']
