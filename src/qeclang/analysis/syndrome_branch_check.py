"""Independent bounded reader for syndrome-branch distance exclusions.

The reader reconstructs a complete forest using its own traversal. Supplied
memberships are checked against the original stabilizer generators; historical
producer node/step counts supply no mathematical or resource assurance.
"""
from qeclang.algebra.polynomial import WorkLimitExceeded
from qeclang.analysis.certificates import verify_css_logical
from .low_weight import LowWeightCheckResult
from .branch_record import parse_record
from .branch_support import BranchWorkspace, branch_options, request, source_id, verify_symmetries


def _columns(checks, work, workspace):
    """Construct column syndromes by physical-site scans, without transposition."""
    # BranchWorkspace already reserves packed columns for the larger sector.
    columns = []
    maximum = 0
    for site in range(checks.ncols):
        work.charge(checks.nrows+2)
        value = sum(((row >> site) & 1) << index for index, row in enumerate(checks.rows))
        columns.append(value)
        maximum = max(maximum, value.bit_count())
    return tuple(columns), maximum


def _choose(checks, selected, blocked, syndrome, remaining, degree, work):
    """Return the canonical violated-row choices, or zero for a closed branch."""
    work.charge()
    if not remaining or syndrome.bit_count() > remaining*degree:
        return 0
    occupied = packed = 0
    best_count, best_options = checks.ncols+1, 0
    forbidden = selected | blocked
    pending = syndrome
    while pending:
        work.charge(4)
        bit = pending & -pending
        index = bit.bit_length()-1
        pending ^= bit
        row = checks.rows[index]
        eligible = row & ~forbidden
        count = eligible.bit_count()
        if count == 0:
            return 0
        if count < best_count:
            best_count, best_options = count, eligible
        if eligible & occupied == 0:
            occupied |= eligible
            packed += 1
            if packed > remaining:
                return 0
    return best_options


def _verify_cover(code, sector, through, memberships, orbits, work, workspace):
    same, checks = (code.hx, code.hz) if sector == 'x' else (code.hz, code.hx)
    for operator, generators in memberships.items():
        work.charge(1+len(generators))
        actual = 0
        for generator in generators:
            actual ^= same.rows[generator]
        if actual != operator:
            raise ValueError('stabilizer leaf coefficients do not reproduce their operator')
    columns, degree = _columns(checks, work, workspace)
    effective = min(code.n, through)
    # Each suspended frame retains selected/blocked/eligible/pending masks,
    # the syndrome, and bounded control data. Used-key masks can be distinct
    # bigint objects from their equal keys in the admitted membership dictionary.
    workspace.reserve(len(memberships)*(code.n+16))
    used, earlier = set(), 0
    for orbit in orbits:
        root = orbit[0]
        workspace.reserve(workspace.frame_bits)
        stack = [(1 << root, earlier, columns[root], effective-1, None, 0)]
        while stack:
            selected, blocked, syndrome, remaining, options, pending = stack[-1]
            if options is None:
                work.charge()
                if not syndrome:
                    if selected not in memberships:
                        raise ValueError('missing stabilizer membership for a regenerated zero-syndrome leaf')
                    used.add(selected)
                    stack.pop()
                    workspace.release(workspace.frame_bits)
                    continue
                options = _choose(checks, selected, blocked, syndrome, remaining, degree, work)
                if not options:
                    stack.pop()
                    workspace.release(workspace.frame_bits)
                    continue
                stack[-1] = selected, blocked, syndrome, remaining, options, options
                continue
            if not pending:
                stack.pop()
                workspace.release(workspace.frame_bits)
                continue
            # Descending traversal differs from production, but child domains
            # retain exclusions of all smaller choices of this particular row.
            work.charge(3)
            site = pending.bit_length()-1
            bit = 1 << site
            stack[-1] = selected, blocked, syndrome, remaining, options, pending ^ bit
            child_blocked = blocked | (options & (bit-1))
            workspace.reserve(workspace.frame_bits)
            stack.append((selected | bit, child_blocked, syndrome ^ columns[site], remaining-1, None, 0))
        work.charge(len(orbit))
        earlier |= sum(1 << site for site in orbit)
    if len(used) != len(memberships):
        raise ValueError('membership stock contains unused stabilizer leaves')


def check_syndrome_branch(code, record, *, max_steps=10_000_000, max_axis=4096,
                          max_bits=100_000_000, max_indices=1_000_000):
    """Check complete exclusion, an upper witness, or a source-bound refusal.

    Automorphism generators must preserve both raw X/Z row multisets. Their
    site orbits cover roots; a root forbids all earlier entire orbits. A branch
    partitions completions by the first added eligible site of its chosen
    violated row. Zero-syndrome stabilizers close a branch by the minimum-logical
    counterexample argument, not by claiming every superset is a stabilizer.

    Steps are this reader's accepted proxy charges. Axis, concurrent packed
    payload and index limits are independent of producer diagnostics. The
    reader never calls the producer, elimination, or a logical search routine.
    """
    work, limits = branch_options(code, max_steps, max_axis, max_bits, max_indices)
    try:
        if type(record) is not dict:
            raise ValueError('syndrome-branch record must be a dictionary')
        request(record.get('sector'), record.get('through'))
        workspace = BranchWorkspace(code, record['through'], limits, reader=True)
        memberships, witness = parse_record(code, record, limits, work, workspace)
        subject, sector = source_id(code), record['sector']
        if record['status'] == 'budget_exhausted':
            return LowWeightCheckResult('no_evidence', work.used, source=subject, sector=sector)
        orbits = verify_symmetries(code, record['permutations'], limits, work, workspace)
        if witness is not None:
            work.charge(code.hx.nrows+code.hz.nrows+2)
            if not verify_css_logical(code, witness):
                raise ValueError('upper witness fails exact physical syndrome or odd-pairing verification')
            return LowWeightCheckResult('checked_witness', work.used, source=subject,
                                         sector=sector, upper_bound=witness.weight)
        _verify_cover(code, sector, record['through'], memberships, orbits, work, workspace)
        return LowWeightCheckResult('checked_exclusion', work.used, source=subject,
                                     sector=sector, excluded_through=record['through'])
    except WorkLimitExceeded as error:
        return LowWeightCheckResult('budget_exhausted', work.used, str(error))
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError) as error:
        return LowWeightCheckResult('invalid_record', work.used, str(error))


__all__ = ['check_syndrome_branch']
