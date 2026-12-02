"""Appendix B generalized bicycle inputs, in the paper's positive first-column convention."""
from qeclang.analysis.structured import analyze_lifted

from benchmark_binomial_distance import require
from cyclic_quotient.physical_oracle import paper_rows

PRIMARY = "https://arxiv.org/pdf/1904.02703#page=20"
PUBLISHED = (
    ("A1", 127, 28, (0, 15, 20, 28, 66), (0, 58, 59, 100, 121), (14, 20)),
    ("A2", 63, 28, (0, 1, 14, 16, 22), (0, 3, 13, 20, 42), (8, 8)),
    ("A3", 24, 6, (0, 2, 8, 15), (0, 2, 12, 17), (8, 8)),
    ("A4", 23, 2, (0, 5, 8, 12), (0, 1, 5, 7), (9, 9)),
    ("A5", 90, 10, (0, 28, 80, 89), (0, 2, 21, 25), (15, 18)),
    ("A6", 450, 50, (0, 97, 372, 425), (0, 50, 265, 390), (15, 15)),
)


def audit_paper(row, lift, sectors, paper):
    from cyclic_quotient.verification import timed
    name, order, k, a, b, d = paper
    row["literature"] = {"id": name, "source": PRIMARY, "a_first_column": a, "b_first_column": b,
                         "reported_n": 2*order, "reported_k": k, "reported_distance_interval": d}
    require((sectors["x"].own, sectors["z"].own) == paper_rows(order, a, b),
            "ordered native Hx/Hz differ from the paper's first-column convention")
    other = timed(row, "general_polynomial_rank", analyze_lifted, lift, backend="polynomial",
                  max_degree=512, max_steps=10_000_000, max_blocks=4, max_operations=100_000)
    row["structured_dimension"] = {"status": other.status, "rank_x": other.rank_x, "rank_z": other.rank_z,
                                   "k": other.k, "steps": other.steps, "reason": other.reason}
    require(other.status == "exact" and other.k == row["reader"]["k"] == k and
            (other.rank_x, other.rank_z) == (sectors["x"].rank, sectors["z"].rank), "published dimension differs")
