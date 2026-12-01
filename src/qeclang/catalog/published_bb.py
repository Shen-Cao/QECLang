"""Versioned recipes from Bravyi et al., arXiv:2308.07915v2, Table 3.

Reported code distances are literature metadata, never native verification
receipts. The two largest cases have reported upper bounds only. Circuit
distance, ancillary qubit counts and decoding performance are not included.
"""
from dataclasses import dataclass

from qeclang.algebra.binary import nonnegative_integer
from qeclang.algebra.polynomial import ArithmeticBudget, WorkLimitExceeded
from qeclang.codes import CSSCode
from qeclang.constructions.lifted import LiftedProduct
from qeclang.symbolic.group_algebra import GroupAlgebraElement
from qeclang.symbolic.matrix import GroupAlgebraMatrix

PUBLISHED_BB_SCHEMA = "qeclang.published_bb.v1"
PUBLISHED_BB_SOURCE = "https://arxiv.org/html/2308.07915v2#S4.T3"
PAPER_CONVENTION = (
    "x=S_l tensor I_m, y=I_l tensor S_m; row r has column r+term modulo (l,m). "
    "Site (i,j) has index i*m+j. VV (paper L) precedes CC (paper R). "
    "Hx=[A|B], Hz=[B^T|A^T], retaining row index i*m+j in both sectors."
)


@dataclass(frozen=True)
class PublishedBBCase:
    id: str
    orders: tuple[int, int]
    a_terms: tuple[tuple[int, int], ...]
    b_terms: tuple[tuple[int, int], ...]
    reported_n: int
    reported_k: int
    reported_distance: int
    distance_status: str
    version: int = 1

    @property
    def case_id(self):
        return self.id

    def to_dict(self):
        """Return detached JSON metadata; no rank or distance analysis is run."""
        distance = {"scope": "code_distance", "status": self.distance_status,
                    "lower_bound": (self.reported_distance
                                    if self.distance_status == "reported_exact" else None),
                    "upper_bound": self.reported_distance}
        return {"schema": PUBLISHED_BB_SCHEMA, "id": self.id, "version": self.version,
                "orders": list(self.orders), "paper_a_terms": [list(t) for t in self.a_terms],
                "paper_b_terms": [list(t) for t in self.b_terms],
                "reported": {"n": self.reported_n, "k": self.reported_k, "distance": distance},
                "parameter_status": "literature_report_only",
                "construction": "LiftedProduct(A,involution(paper_B))",
                "physical_order": PAPER_CONVENTION,
                "provenance": {"source": PUBLISHED_BB_SOURCE, "arxiv": "2308.07915v2",
                               "table": 3, "source_type": "primary_literature"}}


_CASES = (
    PublishedBBCase("bb_72", (6, 6), ((3, 0), (0, 1), (0, 2)),
                    ((0, 3), (1, 0), (2, 0)), 72, 12, 6, "reported_exact"),
    PublishedBBCase("bb_90", (15, 3), ((9, 0), (0, 1), (0, 2)),
                    ((0, 0), (2, 0), (7, 0)), 90, 8, 10, "reported_exact"),
    PublishedBBCase("bb_108", (9, 6), ((3, 0), (0, 1), (0, 2)),
                    ((0, 3), (1, 0), (2, 0)), 108, 8, 10, "reported_exact"),
    PublishedBBCase("bb_144", (12, 6), ((3, 0), (0, 1), (0, 2)),
                    ((0, 3), (1, 0), (2, 0)), 144, 12, 12, "reported_exact"),
    PublishedBBCase("bb_288", (12, 12), ((3, 0), (0, 2), (0, 7)),
                    ((0, 3), (1, 0), (2, 0)), 288, 12, 18, "reported_exact"),
    PublishedBBCase("bb_360", (30, 6), ((9, 0), (0, 1), (0, 2)),
                    ((0, 3), (25, 0), (26, 0)), 360, 12, 24, "reported_upper_bound"),
    PublishedBBCase("bb_756", (21, 18), ((3, 0), (0, 10), (0, 17)),
                    ((0, 5), (3, 0), (19, 0)), 756, 16, 34, "reported_upper_bound"),
)


def published_bb_cases() -> tuple[PublishedBBCase, ...]:
    """Return the seven immutable descriptors in the paper's table order."""
    return _CASES


def bb_case(identifier: str) -> PublishedBBCase:
    """Look up a fixed recipe; unsupported identifiers are never inferred."""
    if type(identifier) is not str:
        raise TypeError("published BB identifier must be a string")
    for case in _CASES:
        if case.id == identifier:
            return case
    raise KeyError(identifier)


def build_published_bb(identifier: str) -> LiftedProduct:
    """Build compact seeds, including even orders, without expanding checks.

Native scalar lifted products use Hx=[a|b*], Hz=[b|a*]. Supplying the
involution of the paper's B therefore preserves its actual ordered checks.
This translation carries no distance promise into the construction object.
    """
    case = bb_case(identifier)
    a = GroupAlgebraElement.from_terms(case.orders, case.a_terms)
    b = GroupAlgebraElement.from_terms(case.orders, case.b_terms).involution()
    return LiftedProduct(GroupAlgebraMatrix(((a,),), 1, case.orders),
                         GroupAlgebraMatrix(((b,),), 1, case.orders))


@dataclass(frozen=True)
class BBConventionCheck:
    status: str
    steps: int
    reason: str | None
    case_id: str
    scope: str = "ordered_paper_css_rows"


def _paper_row(case, row, *, z_sector, meter):
    """Literal paper coordinates; no group-algebra or lift helper is used."""
    meter.charge()
    length, width = case.orders
    first, second = divmod(row, width)
    sites = length * width
    blocks = ((case.b_terms, case.a_terms) if z_sector else (case.a_terms, case.b_terms))
    sign, word = (-1 if z_sector else 1), 0
    for block, terms in enumerate(blocks):
        for dx, dy in terms:
            meter.charge()
            column = block * sites + ((first + sign * dx) % length) * width
            column += (second + sign * dy) % width
            word ^= 1 << column
    return word


def check_published_bb_convention(identifier, code, *, max_sites=4096,
                                  max_bits=10_000_000, max_steps=100_000) -> BBConventionCheck:
    """Compare exact supplied packed rows to the paper's coordinate formula.

Names are ignored; sector labels, generator order and physical coordinates
are fixed. max_sites bounds each axis; max_bits bounds the supplied check
payload plus two expected-row buffers, excluding Python object overhead.
Steps charge one per row setup, monomial and comparison, not bit complexity
or time. A verified result concerns only this convention, not reported k/d.
    """
    case = bb_case(identifier)
    if not isinstance(code, CSSCode):
        raise TypeError("published BB convention checking requires a packed CSSCode")
    sites = nonnegative_integer(max_sites, "max_sites")
    bits = nonnegative_integer(max_bits, "max_bits")
    meter = ArithmeticBudget(max_steps)
    if max(code.n, code.hx.nrows, code.hz.nrows, case.reported_n) > sites:
        return BBConventionCheck("budget_exhausted", 0, "convention axes exceed max_sites", case.id)
    payload = code.n * (code.hx.nrows + code.hz.nrows) + 2 * case.reported_n
    if payload > bits:
        return BBConventionCheck("budget_exhausted", 0, "convention payload exceeds max_bits", case.id)
    count = case.orders[0] * case.orders[1]
    if (code.n, code.hx.nrows, code.hz.nrows) != (case.reported_n, count, count):
        return BBConventionCheck("mismatch", 0, "code shape differs from the paper recipe", case.id)
    try:
        for z_sector, matrix in ((False, code.hx), (True, code.hz)):
            for row in range(count):
                expected = _paper_row(case, row, z_sector=z_sector, meter=meter)
                meter.charge()
                if matrix.rows[row] != expected:
                    reason = f"{'Z' if z_sector else 'X'} row {row} differs from the paper convention"
                    return BBConventionCheck("mismatch", meter.used, reason, case.id)
    except WorkLimitExceeded:
        return BBConventionCheck("budget_exhausted", meter.used,
                                 "convention comparison exceeds max_steps", case.id)
    return BBConventionCheck("verified", meter.used, None, case.id)


def bb_translations(identifier):
    """One-step x and y translations on both physical blocks, old site to new."""
    ell, m = bb_case(identifier).orders
    size = ell * m
    result = []
    for di, dj in ((1, 0), (0, 1)):
        block = [((i+di) % ell)*m + (j+dj) % m for i in range(ell) for j in range(m)]
        result.append(block + [size + site for site in block])
    return result


__all__ = ["PUBLISHED_BB_SCHEMA", "PUBLISHED_BB_SOURCE", "PublishedBBCase", "BBConventionCheck", "bb_translations",
           "published_bb_cases", "bb_case", "build_published_bb", "check_published_bb_convention"]
