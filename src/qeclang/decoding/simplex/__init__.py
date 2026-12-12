"""Structured decoding for the simplex path basis and open repetition products."""
from .dispatch import decode_simplex
from .posterior import admit_posterior, decode_simplex_posterior
from .product import decode_simplex_product
from .seed import decode_simplex_seed, solve_offset
from .spectrum import admit_spectra, simplex_spectra
from .trellis import admit_trellis, decode_simplex_trellis


__all__ = ["decode_simplex", "decode_simplex_product", "decode_simplex_seed", "solve_offset",
           "admit_trellis", "decode_simplex_trellis", "admit_posterior", "decode_simplex_posterior",
           "admit_spectra", "simplex_spectra"]
