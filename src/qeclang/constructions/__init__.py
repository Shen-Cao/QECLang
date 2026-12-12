"""Checked algebraic construction primitives and reference code families."""
from .catalog import bacon_shor, five_qubit, repetition_check, shor, steane, toric
from .products import bicycle, direct_sum, hypergraph_product
from .lifted import LiftedProduct
from .simplex import simplex_check, simplex_supports
from .simplex_product import simplex_product_shape, simplex_repetition

__all__ = ["bacon_shor", "five_qubit", "repetition_check", "shor", "steane", "toric",
           "bicycle", "direct_sum", "hypergraph_product", "LiftedProduct",
           "simplex_check", "simplex_supports", "simplex_product_shape", "simplex_repetition"]
