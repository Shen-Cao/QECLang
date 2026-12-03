"""Verified direct-sum reductions and original-label maps for scalar cyclic lifts."""

from .factor import admit_cyclic_components, check_cyclic_components, factor_cyclic_components
from .model import SCHEMA, ComponentLimits, UnsupportedComponents, validate_component_certificate
from .relation import ComponentRelation

__all__ = [
    "SCHEMA",
    "ComponentLimits",
    "ComponentRelation",
    "UnsupportedComponents",
    "admit_cyclic_components",
    "check_cyclic_components",
    "factor_cyclic_components",
    "validate_component_certificate",
]
