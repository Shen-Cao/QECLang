"""Bounded regional logical search with portable global upper witnesses.

Completed regional minima/absence are exact computation reports. Only the
returned logical certificate is independently checkable; a Gray-code prefix
supplies no excluded weight layer and no global distance lower bound.
"""
from dataclasses import asdict, dataclass, fields

from qeclang.algebra.tracked import tracked_basis
from qeclang.analysis.certificate_io import certificate_record, presentation_fingerprint, verify_certificate_record
from qeclang.analysis.certificates import LogicalWitness
from qeclang.codes import CSSCode


@dataclass(frozen=True)
class RegionSearchLimits:
    max_axis: int = 4096
    max_region: int = 128
    max_matrix_bits: int = 8_000_000
    max_candidates: int = 1_000_000
    max_steps: int = 5_000_000

    def __post_init__(self):
        for item in fields(self):
            value = getattr(self, item.name)
            if type(value) is not int or value < 0:
                raise ValueError(f'{item.name} must be a nonnegative integer')


class _Stopped(Exception):
    def __init__(self, resource, requested, available):
        self.detail = dict(resource=resource, requested=requested, available=available)
        super().__init__(f'{resource} requires {requested}, available {available}')


class _Work:
    def __init__(self, maximum):
        self.maximum, self.used = maximum, 0

    def charge(self, amount=1):
        if amount > self.maximum-self.used:
            raise _Stopped('max_steps', amount, self.maximum-self.used)
        self.used += amount


def _bound(value, maximum, resource):
    if value > maximum:
        raise _Stopped(resource, value, maximum)


def _region(region, n, maximum, work):
    """Consume at most maximum+1 elements, including an oversized iterator."""
    iterator, values, sentinel = iter(region), set(), object()
    while True:
        work.charge()
        site = next(iterator, sentinel)
        if site is sentinel:
            break
        _bound(len(values)+1, maximum, 'max_region')
        if type(site) is not int or not 0 <= site < n:
            raise ValueError('region sites must be plain integers within the physical code')
        if site in values:
            raise ValueError('region sites must be distinct')
        values.add(site)
    work.charge(len(values)*max(1, len(values).bit_length()))
    return tuple(sorted(values))


def _payload(n, same_rows, opposite_rows, size):
    """Conservative simultaneous packed payload, including full-coordinate tags."""
    dep, stabilizer = min(size, opposite_rows), min(n, same_rows)
    return (n*(same_rows+opposite_rows) + dep*(opposite_rows+n)
            + stabilizer*(n+same_rows) + 2*size*n + 8*n
            + (4*size+2*stabilizer)*max(1, n.bit_length())
            + 16*(dep+stabilizer+size))


def _kernel(opposite, support, work):
    """Insert syndrome columns, retaining dependencies as full physical masks."""
    independent, kernel = {}, []
    for site in support:
        work.charge(1+opposite.nrows)
        syndrome = sum(((row >> site) & 1) << index for index, row in enumerate(opposite.rows))
        physical = 1 << site
        while syndrome:
            work.charge()
            pivot = (syndrome & -syndrome).bit_length()-1
            if pivot not in independent:
                independent[pivot] = syndrome, physical
                break
            syndrome ^= independent[pivot][0]
            physical ^= independent[pivot][1]
        if not syndrome:
            work.charge()
            kernel.append(physical)
    return tuple(kernel)


def _residual(word, basis, pivots, work):
    # Complete fixed-pivot reduction is linear. Stopping at the first free
    # pivot would break the Gray-update identity for residuals.
    for pivot in pivots:
        work.charge()
        if (word >> pivot) & 1:
            word ^= basis[pivot][0]
    return word


def _certify(code, sector, word, residual, basis, pivots, work):
    work.charge()
    dual = residual & -residual
    for pivot in reversed(pivots):
        work.charge()
        if (basis[pivot][0] & dual).bit_count() % 2:
            dual ^= 1 << pivot
    work.charge(2*(code.hx.nrows+code.hz.nrows+3))
    record = certificate_record(code, LogicalWitness(sector, word, dual, word.bit_count()))
    if not verify_certificate_record(code, record, max_axis=code.n, max_bits=2*code.n):
        raise ArithmeticError('regional upper witness failed independent physical verification')
    return record


def find_region_logical(code: CSSCode, sector, region, *, limits=RegionSearchLimits()) -> dict:
    """Minimize physical weight among nontrivial sector cycles supported in region.

    Every stabilizer test uses the full original same-sector generator space,
    including combinations whose outside-region components cancel. Independent
    column dependencies form the regional kernel. Their full-space residuals
    make each streamed Gray-code update two XORs without discarding stabilizer
    directions that can reduce physical weight. If all kernel-basis residuals
    vanish, kernel inclusion establishes regional absence without enumeration.

    max_steps charges admission, elimination, projection, enumeration and witness
    checks; bigint costs, hashing and JSON bookkeeping are outside this proxy.
    max_matrix_bits is a conservative simultaneous payload estimate, excluding
    Python object overhead. candidates_started/classified count nonzero kernel
    vectors; a certification refusal may leave a classified improvement without
    releasing it. Previously verified upper evidence survives every refusal.
    Invalid source/sector/site data raises; resource refusal returns partial data.
    """
    if not isinstance(code, CSSCode) or not isinstance(limits, RegionSearchLimits):
        raise TypeError('regional search requires a packed CSSCode and RegionSearchLimits')
    if sector not in ('x', 'z'):
        raise ValueError('sector must be x or z')
    if code.n.bit_length() > 4096:
        raise ValueError('source dimension exceeds portable integer bounds')
    same, opposite = (code.hx, code.hz) if sector == 'x' else (code.hz, code.hx)
    work = _Work(limits.max_steps)
    result = dict(schema='qeclang.region_logical.v1', status='budget_exhausted',
                  scope='region_supported_sector_logicals', source=None, sector=sector, n=code.n,
                  region=None, outcome='unresolved', upper_bound=None, upper_witness=None,
                  regional_minimum=None, regional_assurance=None, upper_assurance=None,
                  kernel_dimension=None, candidates_started=0, candidates_classified=0,
                  steps=0, stage='admission', reason=None, stop=None, payload_bits=0, limits=asdict(limits))
    try:
        _bound(max(code.n, same.nrows, opposite.nrows), limits.max_axis, 'max_axis')
        result['payload_bits'] = code.n*(same.nrows+opposite.nrows)
        _bound(result['payload_bits'], limits.max_matrix_bits, 'max_matrix_bits')
        support = _region(region, code.n, limits.max_region, work)
        result['region'] = list(support)
        result['payload_bits'] = _payload(code.n, same.nrows, opposite.nrows, len(support))
        _bound(result['payload_bits'], limits.max_matrix_bits, 'max_matrix_bits')
        result['source'] = presentation_fingerprint(code)
        result['stage'] = 'kernel'
        kernel = _kernel(opposite, support, work)
        dimension = result['kernel_dimension'] = len(kernel)
        inclusion = dimension == 0
        if dimension:
            result['stage'] = 'stabilizer_basis'
            basis = tracked_basis(same.rows, work)
            work.charge(len(basis)*max(1, len(basis).bit_length()))
            pivots = tuple(sorted(basis))
            result['stage'] = 'residuals'
            residuals = tuple(_residual(word, basis, pivots, work) for word in kernel)
            result['stage'] = 'kernel_inclusion'
            work.charge(dimension)
            inclusion = not any(residuals)
            # Bound the scan without building an enormous 2**dimension integer.
            complete = inclusion or dimension <= limits.max_candidates.bit_length()
            total = 0 if inclusion else (1 << dimension)-1 if complete else limits.max_candidates+1
            count = min(total, limits.max_candidates)
            word = residual = 0
            for index in range(1, count+1):
                result['stage'] = 'enumeration'
                work.charge(3)
                result['candidates_started'] += 1
                changed = (index & -index).bit_length()-1
                word ^= kernel[changed]
                residual ^= residuals[changed]
                weight = word.bit_count()
                result['candidates_classified'] += 1
                if residual and (result['upper_bound'] is None or weight < result['upper_bound']):
                    result['stage'] = 'certification'
                    certificate = _certify(code, sector, word, residual, basis, pivots, work)
                    result.update(upper_bound=weight, upper_witness=certificate,
                                  outcome='witness', upper_assurance='independently_checked')
            if total > count:
                result['stage'] = 'enumeration'
                raise _Stopped('max_candidates', 1, 0)
        result.update(status='completed', stage='complete', regional_minimum=result['upper_bound'],
                      outcome='witness' if result['upper_witness'] else 'no_logical_in_region',
                      regional_assurance='kernel_inclusion_computation' if inclusion else 'exhaustive_computation')
    except _Stopped as error:
        result.update(reason=str(error), stop=error.detail)
    result['steps'] = work.used
    return result


__all__ = ['RegionSearchLimits', 'find_region_logical']
