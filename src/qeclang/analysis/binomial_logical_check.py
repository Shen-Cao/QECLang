"""Independent physical-cycle inspection and bounded conversion to native CSS witnesses."""
from dataclasses import asdict

from qeclang.algebra.polynomial import WorkLimitExceeded
from qeclang.codes import CSSCode
from qeclang.constructions import LiftedProduct
from .binomial_distance import BinomialLimits, check_binomial_distance
from .binomial_geometry import manhattan, optimal_conjugate
from .binomial_logicals import BinomialLogicalLimits, PRODUCT_SCHEMA, SCHEMA
from .binomial_product_winding import ProductWitnessGeometry
from .binomial_winding import overlap_is_odd, period_class, support_class


_FIELDS = ("schema", "source", "distance_certificate", "sector", "component", "winding", "conjugate_winding",
           "distance", "conjugate_weight", "operator", "dual")
_FACTS = ("evidence", "source", "sector", "component", "distance", "weight", "conjugate_weight",
          "dual_weight", "operator_class", "dual_class")


def _integer(value, bits, *, signed=False):
    if type(value) is not int or (not signed and value < 0):
        raise ValueError("expected a canonical witness integer")
    if value.bit_length() > bits:
        raise WorkLimitExceeded("witness integer exceeds max_integer_bits")


def _vector(value, bits):
    if type(value) is not list or len(value) != 2:
        raise ValueError("winding must be a two-dimensional integer vector")
    for v in value:
        _integer(v, bits, signed=True)
    return tuple(value)


class _Work:
    def __init__(self, out, maximum):
        self.out = out
        self.maximum = maximum

    def charge(self):
        if self.out["steps"] == self.maximum:
            raise WorkLimitExceeded("physical witness checks exceed max_steps")
        self.out["steps"] += 1


def check_binomial_logical(lift, record, *, limits=BinomialLogicalLimits()):
    """Check the submitted supports in the lift's original physical site order.

    The native distance certificate supplies the period basis and block
    distance. Each supplied edge costs one path unit and one support index for
    the bounded incidence, winding and overlap passes. Arithmetic units cover
    the original certificate and three fixed groups for metadata, winding and
    conjugate optimality. For a product of r cyclic factors, coordinate work
    is r per supplied edge. The prefix-index gcds and construction of the
    component anchor also draw from the arithmetic budget. No allocation
    scales with the number of group elements or cosets.
    """
    if not isinstance(lift, LiftedProduct) or not isinstance(limits, BinomialLogicalLimits):
        raise TypeError("expected a LiftedProduct and BinomialLogicalLimits")
    out = dict(schema="qeclang.binomial_logical_inspection.v1", status="invalid_record", reason=None,
               steps=0, support_indices=0, path_steps=0, coordinate_steps=0, component_anchor=None,
               operator_anchor=None, limits=asdict(limits), **dict.fromkeys(_FACTS))
    factors = len(lift.a.orders)
    product = factors > 1
    work = _Work(out, limits.max_steps)
    try:
        if factors > limits.max_factors:
            raise WorkLimitExceeded("cyclic factor count exceeds max_factors")
        fields = (*_FIELDS, "operator_offset") if product else _FIELDS
        if (type(record) is not dict or len(record) != len(fields) or not all(k in record for k in fields)
                or record["schema"] != (PRODUCT_SCHEMA if product else SCHEMA)):
            raise ValueError("invalid binomial logical certificate schema or fields")
        dc = record["distance_certificate"]
        checked = check_binomial_distance(lift, dc, limits=BinomialLimits(
            max_integer_bits=limits.max_integer_bits, max_steps=limits.max_steps, max_factors=limits.max_factors))
        out["steps"] = checked["steps"]
        if checked["status"] != "checked":
            return {**out, "status": checked["status"], "reason": checked["reason"]}
        work.charge()
        bits = limits.max_integer_bits
        if type(record["source"]) is not str or record["source"] != checked["source"]:
            raise ValueError("physical witness is bound to a different construction")
        sector, component = record["sector"], record["component"]
        distance, conjugate_weight = record["distance"], record["conjugate_weight"]
        for value in (component, distance, conjugate_weight):
            _integer(value, bits)
        components = checked["k"] // 2
        if sector not in ("x", "z") or component >= components or distance != checked["distance"]:
            raise ValueError("invalid sector, component, or claimed distance")
        operator, dual = record["operator"], record["dual"]
        if type(operator) is not list or (dual is not None and type(dual) is not list):
            raise ValueError("operator and optional dual must be canonical support arrays")
        count = len(operator) + (0 if dual is None else len(dual))
        if count > limits.max_support_indices or count > limits.max_path_steps:
            raise WorkLimitExceeded("supplied support exceeds max_support_indices or max_path_steps")
        if product and factors*count > limits.max_coordinate_steps:
            raise WorkLimitExceeded("supplied support exceeds max_coordinate_steps")
        if len(operator) != distance or (dual is not None and len(dual) != conjugate_weight):
            raise ValueError("physical support weight differs from the claimed weight")

        work.charge()
        basis = dc["basis"]
        w, t = _vector(record["winding"], bits), _vector(record["conjugate_winding"], bits)
        op_class, partner_class = period_class(w, basis), period_class(t, basis)
        if manhattan(w) != distance or op_class == (0, 0):
            raise ValueError("winding is not a shortest nontrivial period")
        if (op_class[0]*partner_class[1]-op_class[1]*partner_class[0]) % 2 != 1:
            raise ValueError("declared conjugate winding does not pair oddly")
        work.charge()
        if manhattan(t) != conjugate_weight or manhattan(optimal_conjugate(basis, w)) != conjugate_weight:
            raise ValueError("declared conjugate is not a minimum odd-pairing period")

        geometry = None
        if product:
            offset = _vector(record["operator_offset"], bits)
            geometry = ProductWitnessGeometry.from_lift(lift, component, components, offset, work)
        else:
            a, b = (sorted(term[0] for term in seed.rows[0][0].terms) for seed in (lift.a, lift.b))

        def actual_class(sites, kind):
            out["support_indices"] += len(sites)
            out["path_steps"] += len(sites)
            if geometry is not None:
                out["coordinate_steps"] += factors*len(sites)
                return geometry.support_class(sites, kind, basis, bits, primary=kind == sector)
            return support_class(sites, sector=kind, order=lift.a.orders[0], a=a, b=b, components=components,
                                 component=component, basis=basis, integer_bits=bits)

        if actual_class(operator, sector) != op_class:
            raise ValueError("physical operator disagrees with its declared winding class")
        if dual is not None:
            if actual_class(dual, "x" if sector == "z" else "z") != partner_class:
                raise ValueError("physical conjugate disagrees with its declared winding class")
            if not overlap_is_odd(operator, dual):
                raise ValueError("physical operator and conjugate do not overlap oddly")
        out.update(status="checked", evidence="operator_only" if dual is None else "paired",
                   source=checked["source"], sector=sector, component=component,
                   distance=distance, weight=len(operator), conjugate_weight=conjugate_weight,
                   dual_weight=None if dual is None else len(dual), operator_class=list(op_class),
                   dual_class=None if dual is None else list(partner_class))
        if geometry is not None:
            out.update(component_anchor=list(geometry.component_anchor), operator_anchor=list(geometry.operator_anchor))
    except WorkLimitExceeded as error:
        out.update(status="budget_exhausted", reason=str(error))
    except ValueError as error:
        out.update(status="invalid_record", reason=str(error))
    return out


def to_native_binomial_witness(lift, record, *, code=None, limits=BinomialLogicalLimits(),
                               max_axis=4096, max_matrix_bits=8_000_000, max_word_bits=100_000,
                               max_lift_comparison_units=1_000_000):
    """Bind a paired sparse witness to a verified packed ordered CSS presentation.

    Omitting code opts into bounded physical lowering. Matrix payload counts
    the two check matrices and their validation product, and max_word_bits
    bounds two physical words in aggregate. The source comparison works on
    the original rows, including their order. No logical dual is solved for.
    """
    from .certificate_io import certificate_record, verify_certificate_record
    from .certificates import LogicalWitness
    from qeclang.workflow.lift_relations import check_lift, comparison_units

    budgets = dict(max_axis=max_axis, max_matrix_bits=max_matrix_bits, max_word_bits=max_word_bits,
                   max_lift_comparison_units=max_lift_comparison_units)
    if any(type(v) is not int or not 0 <= v < 2**63 for v in budgets.values()):
        raise ValueError("native admission limits must be nonnegative bounded integers")
    if code is not None and not isinstance(code, CSSCode):
        raise TypeError("native witness conversion requires a packed CSSCode")
    out = dict(schema="qeclang.binomial_logical_native.v1", status=None, reason=None, source=None,
               presentation=None, certificate=None, comparison_units=0, limits=budgets)
    if not isinstance(limits, BinomialLogicalLimits):
        raise TypeError("expected BinomialLogicalLimits")
    # Snapshot only fixed-size metadata and admitted site arrays. Later
    # expansion or a caller-supplied code cannot change which labels we pack.
    if type(record) is dict and len(record) in (len(_FIELDS), len(_FIELDS)+1):
        op, dual = record.get("operator"), record.get("dual")
        if type(op) is list and (dual is None or type(dual) is list):
            cap = min(limits.max_support_indices, limits.max_path_steps)
            if isinstance(lift, LiftedProduct) and len(lift.a.orders) > 1:
                cap = min(cap, limits.max_coordinate_steps//len(lift.a.orders))
            if len(op) + (len(dual) if dual is not None else 0) <= cap:
                record = {**record, "operator": op[:cap+1], "dual": None if dual is None else dual[:cap+1]}
    sparse = check_binomial_logical(lift, record, limits=limits)
    if sparse["status"] != "checked":
        return {**out, "status": sparse["status"], "reason": sparse["reason"]}
    if sparse["evidence"] == "operator_only":
        return {**out, "status": "operator_only", "reason": "native witness requires an explicit opposite-sector dual"}
    n = lift.n
    mx, mz = lift.check_counts
    required = (max(n, mx, mz), (mx+mz)*n+mx*mz, 2*n, comparison_units(lift))
    for (key, maximum), cost in zip(budgets.items(), required):
        if cost > maximum:
            return {**out, "status": "budget_exhausted", "reason": f"native witness conversion exceeds {key}"}
    if code is None:
        code = lift.lower(max_sites=max_axis, max_blocks=4, max_bits=max_matrix_bits)
    try:
        out["comparison_units"] = required[-1]
        check_lift(lift, code)
        operator = sum(1 << site for site in record["operator"])
        dual = sum(1 << site for site in record["dual"])
        certificate = certificate_record(code, LogicalWitness(sparse["sector"], operator, dual, sparse["weight"]))
        if not verify_certificate_record(code, certificate, max_axis=max_axis, max_bits=max_word_bits):
            raise ValueError("native CSS witness failed independent verification")
    except ValueError as error:
        return {**out, "status": "invalid_record", "reason": str(error)}
    return {**out, "status": "checked", "source": sparse["source"],
            "presentation": certificate["source"], "certificate": certificate}


__all__ = ["check_binomial_logical", "to_native_binomial_witness"]
