"""Bounded syndrome-guided proofs excluding minimum nontrivial CSS supports.

A nonempty stabilizer subset cannot occur inside a minimum nontrivial logical
support: removing it leaves a smaller nontrivial cycle. This permits closing a
zero-syndrome stabilizer node without asserting anything about all supersets.
"""
from qeclang.algebra.binary import set_bits
from qeclang.algebra.polynomial import WorkLimitExceeded
from qeclang.algebra.tracked import tracked_basis, tracked_reduce
from .low_weight import _counterexample
from .branch_support import (BRANCH_SCHEMA, BRANCH_DOMAIN, BranchWorkspace, assemble,
                             branch_options, branch_record_id, request, source_id, verify_symmetries)


class _Found(Exception):
    def __init__(self, witness):
        self.witness = witness


class _Search:
    def __init__(self, code, sector, through, subject, work, workspace):
        self.code, self.sector, self.subject = code, sector, subject
        self.same, self.checks = ((code.hx, code.hz) if sector == "x" else (code.hz, code.hx))
        self.through, self.work, self.workspace = min(through, code.n), work, workspace
        self.basis, self.memberships, self.nodes = None, {}, 0
        work.charge(code.n + self.checks.nrows)
        self.columns = [0]*code.n
        for index, row in enumerate(self.checks.rows):
            for site in set_bits(row):
                work.charge()
                self.columns[site] |= 1 << index
        work.charge(code.n)
        self.degree = max((word.bit_count() for word in self.columns), default=0)

    def _choices(self, selected, blocked, syndrome, remaining):
        self.work.charge()
        if not remaining or syndrome.bit_count() > remaining*self.degree:
            return 0
        best_count, best, occupied, packed = self.code.n + 1, 0, 0, 0
        forbidden = selected | blocked
        for index in set_bits(syndrome):
            self.work.charge(4)
            eligible = self.checks.rows[index] & ~forbidden
            count = eligible.bit_count()
            if not count:
                return 0
            if count < best_count:
                best_count, best = count, eligible
            if not eligible & occupied:
                occupied |= eligible
                packed += 1
                if packed > remaining:
                    return 0
        return best

    def _membership(self, operator):
        self.work.charge()
        if operator in self.memberships:
            return
        if self.basis is None:
            n, m = self.code.n, self.same.nrows
            self.workspace.reserve(2*min(n, m)*(n+m) + 2*(n+m))
            self.basis = tracked_basis(self.same.rows, self.work)
        coefficients, free = tracked_reduce(operator, self.basis, self.work)
        if coefficients is None:
            self.workspace.reserve(6*self.code.n)
            raise _Found(_counterexample(self.code, self.sector, operator, free,
                                         self.basis, self.subject, self.work))
        count = coefficients.bit_count()
        self.workspace.add_indices(count)
        self.workspace.reserve(3*self.code.n+32 + count*max(1, self.same.nrows.bit_length()))
        self.work.charge(1+count)
        self.memberships[operator] = list(set_bits(coefficients))

    def run(self, orbits):
        earlier = 0
        for orbit in orbits:
            self.work.charge()
            root = orbit[0]
            current = (1 << root, earlier, self.columns[root], self.through-1)
            stack = []
            while True:
                self.work.charge()
                self.nodes += 1
                selected, blocked, syndrome, remaining = current
                if not syndrome:
                    self._membership(selected)
                    choices = 0
                else:
                    choices = self._choices(selected, blocked, syndrome, remaining)
                if choices:
                    self.workspace.reserve(self.workspace.frame_bits)
                    self.work.charge(3)
                    bit = choices & -choices
                    site = bit.bit_length()-1
                    stack.append((selected, blocked, syndrome, remaining, choices ^ bit, bit))
                    current = selected | bit, blocked, syndrome ^ self.columns[site], remaining-1
                    continue
                while stack:
                    selected, blocked, syndrome, remaining, pending, prefix = stack[-1]
                    if pending:
                        self.work.charge(3)
                        bit = pending & -pending
                        site = bit.bit_length()-1
                        stack[-1] = selected, blocked, syndrome, remaining, pending ^ bit, prefix | bit
                        current = (selected | bit, blocked | prefix,
                                   syndrome ^ self.columns[site], remaining-1)
                        break
                    self.work.charge()
                    stack.pop()
                    self.workspace.release(self.workspace.frame_bits)
                else:
                    break
            self.work.charge(len(orbit))
            earlier |= sum(1 << site for site in orbit)

    def proof(self):
        count = len(self.memberships)
        self.workspace.reserve(count*(self.code.n+16))
        self.work.charge(count*max(1, count.bit_length()))
        operators = sorted(self.memberships)
        result = []
        for operator in operators:
            self.work.charge()
            result.append({"operator": hex(operator), "generators": self.memberships[operator]})
        return result


def certify_syndrome_branch(code, sector, through, *, permutations=(), max_steps=10_000_000,
                            max_axis=4096, max_bits=100_000_000, max_indices=1_000_000):
    """Return complete exclusion, a checked logical upper, or an explicit refusal.

Each permutation must preserve both actual CSS row multisets. Their generated
site orbits determine roots in least-site order; only entire earlier orbits
are blocked at a root. Later selections need not increase in physical index.

At a nonzero syndrome, choose the violated row with least eligible cardinality
(row-index tie break), then partition completions by their first eligible site.
Pruning uses empty choices, a global column-degree bound and a greedy disjoint
packing of eligible violated rows in original row order. No heuristic prune is
accepted. Membership entries are unique nonzero leaves sorted numerically.

Steps charge accepted admission/algebra/traversal/output proxies, excluding
hashing and integer bit complexity. nodes counts visited nonempty supports and
is historical only. max_bits covers simultaneous packed/index payload proxies;
max_indices is shared by permutation coordinates and membership coefficients.
Refusals expose no partial claim; pre-admission refusals may have permutations=[]
even if an unadmitted batch was supplied. Invalid admitted inputs raise.
    """
    work, limits = branch_options(code, max_steps, max_axis, max_bits, max_indices)
    request(sector, through)
    subject, admitted, search = source_id(code), [], None
    try:
        workspace = BranchWorkspace(code, through, limits, reader=False)
        orbits = verify_symmetries(code, permutations, limits, work, workspace)
        work.charge(len(permutations)*(code.n+1))
        admitted = [list(permutation) for permutation in permutations]
        search = _Search(code, sector, through, subject, work, workspace)
        search.run(orbits)
        memberships = search.proof()
        return assemble(subject, sector, through, "excluded", work.used, search.nodes,
                        admitted, memberships=memberships)
    except _Found as found:
        return assemble(subject, sector, through, "found", work.used, search.nodes,
                        admitted, witness=found.witness)
    except WorkLimitExceeded as error:
        return assemble(subject, sector, through, "budget_exhausted", work.used,
                        0 if search is None else search.nodes, admitted, reason=str(error))


__all__ = ["BRANCH_SCHEMA", "BRANCH_DOMAIN", "branch_record_id", "certify_syndrome_branch"]
