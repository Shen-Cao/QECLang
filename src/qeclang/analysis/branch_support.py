"""Admission, identities and bounded symmetry checks for branch certificates."""
from collections import Counter
from hashlib import sha256
import json

from qeclang.algebra.binary import set_bits
from qeclang.algebra.polynomial import WorkLimitExceeded
from .low_weight_support import base_budget, options as branch_options, request, source_id

BRANCH_SCHEMA = "qeclang.syndrome_branch.v1"
BRANCH_DOMAIN = b"qeclang.syndrome_branch.v1\x00"
FIELDS = frozenset(("schema", "record_id", "source", "sector", "through", "status", "steps",
                    "claim", "memberships", "witness", "reason", "permutations", "nodes"))


class BranchWorkspace:
    """Simultaneous packed/index payload proxy; excludes Python object overhead.

Source checks, symmetry dictionaries, packed columns, orbit arrays and two
current frames are reserved up front. Callers add retained membership/basis
payload and each live DFS frame. Permutation references and coefficient indices
share max_indices; a second syntax pass does not reserve the same array twice.
    """

    def __init__(self, code, through, limits, *, reader=True):
        request("x", through)
        n, mx, mz = code.n, code.hx.nrows, code.hz.nrows
        self.n, self.maximum, self.indices_maximum = n, limits["max_bits"], limits["max_indices"]
        self.used, self.indices, self._permutation_count = base_budget(code, limits), 0, None
        self.index_width = max(1, n.bit_length(), mx.bit_length(), mz.bit_length())
        self.frame_bits = 5*n + 2*max(mx, mz) + 16*self.index_width + 32
        auxiliary = (2*max(mx, mz)*(n+self.index_width+16) + n*max(mx, mz)
                     + 12*n*self.index_width + 4*max(mx, mz) + 2*self.frame_bits)
        if n == mx == mz == 0:
            auxiliary = 0
        self.reserve(auxiliary)

    def reserve(self, bits):
        if bits > self.maximum - self.used:
            raise WorkLimitExceeded("branch concurrent payload exceeds max_bits")
        self.used += bits

    def release(self, bits):
        self.used -= bits

    def add_indices(self, count):
        if count > self.indices_maximum - self.indices:
            raise WorkLimitExceeded("branch proof/permutations exceed max_indices")
        self.indices += count

    def reserve_permutations(self, count):
        if self._permutation_count is None:
            self.add_indices(count*self.n)
            self.reserve(count*(2*self.n*self.index_width + 32))
            self._permutation_count = count
        elif count != self._permutation_count:
            raise ValueError("permutation batch changed after admission")


def admit_permutations(code, permutations, limits, meter, workspace):
    """Validate finite bijection arrays before hashing or applying their action."""
    if type(permutations) not in (tuple, list):
        raise ValueError("permutations must be a finite array of site bijections")
    workspace.reserve_permutations(len(permutations))
    for permutation in permutations:
        meter.charge()
        if type(permutation) not in (tuple, list) or len(permutation) != code.n:
            raise ValueError("permutation width must equal the physical width")
        seen = set()
        for site in permutation:
            meter.charge()
            if type(site) is not int or not 0 <= site < code.n or site in seen:
                raise ValueError("permutation must contain each physical site exactly once")
            seen.add(site)


def verify_symmetries(code, permutations, limits, meter, workspace):
    """Check actual X/Z row multisets and return sorted generated site orbits.

No row-space solving or rank computation is used. Both sector labels and the
original check multiplicities are preserved by every supplied permutation.
    """
    admit_permutations(code, permutations, limits, meter, workspace)
    for permutation in permutations:
        for matrix in (code.hx, code.hz):
            meter.charge(matrix.nrows)
            remaining = Counter(matrix.rows)
            for row in matrix.rows:
                meter.charge()
                transformed = 0
                for site in set_bits(row):
                    meter.charge()
                    transformed |= 1 << permutation[site]
                meter.charge()
                if not remaining.get(transformed, 0):
                    raise ValueError("permutation does not preserve both CSS row multisets")
                remaining[transformed] -= 1
    meter.charge(2*code.n)
    parents, sizes = list(range(code.n)), [1]*code.n

    def root(site):
        while parents[site] != site:
            meter.charge()
            parents[site] = parents[parents[site]]
            site = parents[site]
        return site

    for permutation in permutations:
        for site, image in enumerate(permutation):
            meter.charge()
            left, right = root(site), root(image)
            if left != right:
                if sizes[left] < sizes[right]:
                    left, right = right, left
                parents[right] = left
                sizes[left] += sizes[right]
    groups = {}
    for site in range(code.n):
        meter.charge()
        groups.setdefault(root(site), []).append(site)
    meter.charge(code.n + len(groups))
    # Ascending site insertion orders both each orbit and its first occurrence.
    return tuple(tuple(group) for group in groups.values())


def branch_record_id(record):
    """Hash a branch record; hashing alone does not verify any claim."""
    if record.get("schema") != BRANCH_SCHEMA:
        raise ValueError("unsupported branch identity schema")
    digest = sha256(BRANCH_DOMAIN)
    body = {key: value for key, value in record.items() if key != "record_id"}
    encoder = json.JSONEncoder(sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
    for chunk in encoder.iterencode(body):
        digest.update(chunk.encode("utf-8"))
    return digest.hexdigest()


def assemble(source, sector, through, status, steps, nodes, permutations, *,
             memberships=None, witness=None, reason=None):
    claim = ({"predicate": "nontrivial_weight_exclusion", "through": through} if status == "excluded"
             else {"predicate": "distance_upper_bound", "upper_bound": witness["claim"]["distance_upper_bound"]}
             if status == "found" else None)
    result = {"schema": BRANCH_SCHEMA, "source": source, "sector": sector, "through": through,
              "status": status, "steps": steps, "nodes": nodes, "permutations": permutations,
              "claim": claim, "memberships": memberships, "witness": witness, "reason": reason}
    result["record_id"] = branch_record_id(result)
    return result


__all__ = ["BRANCH_SCHEMA", "BRANCH_DOMAIN", "FIELDS", "BranchWorkspace", "branch_options",
           "request", "source_id", "admit_permutations", "verify_symmetries", "branch_record_id", "assemble"]
