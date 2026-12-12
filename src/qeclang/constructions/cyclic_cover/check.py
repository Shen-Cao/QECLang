"""Independently recover each affine image's rank in the prescribed divisor domain."""
from math import gcd

from qeclang.algebra.polynomial import ArithmeticBudget, WorkLimitExceeded
from .. import records
from ..cyclic_affine import AffineLimits
from ..cyclic_domain import CyclicDivisorSpec, DivisorLimits, check_cyclic_count
from ..cyclic_domain.count import count_and_rank
from .model import SCHEMA, CoverLimits, report


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _keys(value, fields):
    return type(value) is dict and len(value) == len(fields) and all(key in value for key in fields)


def _fits(spec, policy):
    terms = spec.weight_a + spec.weight_b
    return (spec.order <= policy.max_order and terms <= policy.max_terms
            and (12 * terms + 16) * spec.order.bit_length() <= policy.max_bits)


def _header(spec, row, limits):
    shape = report(spec, limits)
    _require(_keys(row, shape) and row["schema"] == SCHEMA and _keys(row["spec"], shape["spec"])
             and CyclicDivisorSpec.from_dict(row["spec"]) == spec, "wrong affine cover schema or domain")
    policy, expected = row["limits"], shape["limits"]
    _require(_keys(policy, expected) and _keys(policy["affine"], expected["affine"])
             and _keys(policy["domain"], expected["domain"]), "invalid historical cover policy")
    old = CoverLimits(**{**policy, "affine": AffineLimits(**policy["affine"]),
                         "domain": DivisorLimits(**policy["domain"])})
    used = row["usage"]
    _require(_keys(used, shape["usage"]) and all(type(v) is int and v >= 0 for v in used.values())
             and used["index_steps"] <= old.domain.max_steps and used["affine_steps"] <= old.affine.max_steps
             and used["rank_steps"] == used["distinct_supports"] == 0, "invalid producer accounting")
    groups, covered, size = row["groups"], row["covered"], row["size"]
    _require(type(groups) is list and type(covered) is int and type(row["complete"]) is bool,
             "invalid coverage declarations")
    if row["status"] in ("budget_exhausted", "invalid_record"):
        _require(size is row["count"] is None and not (row["complete"] or covered or groups)
                 and type(row["reason"]) is str and row["reason"], "refusal carries coverage")
        return False
    _require(type(size) is int and 0 <= covered <= size and row["complete"] == (covered == size),
             "invalid covered prefix length")
    _require((row["complete"] and row["status"] == "complete" and row["reason"] is None)
             or (not row["complete"] and row["status"] == "partial"
                 and type(row["reason"]) is str and row["reason"]), "inconsistent cover status")
    _require(covered <= old.max_members and len(groups) <= old.max_groups
             and (not covered or _fits(spec, old.affine)), "coverage exceeds historical limits")
    if covered > limits.max_members or len(groups) > limits.max_groups:
        raise WorkLimitExceeded("affine cover exceeds reader max_members or max_groups")
    if covered and not _fits(spec, limits.affine):
        raise WorkLimitExceeded("cover exceeds affine max_order, max_terms or max_bits")
    count = row["count"]
    _require(_keys(count, ("schema", "status", "limits", "spec", "count_a", "count_b", "size",
                           "dimension_floor", "steps")) and _keys(count["spec"], shape["spec"])
             and _keys(count["limits"], expected["domain"]) and count["limits"] == policy["domain"]
             and count["steps"] == used["index_steps"], "inconsistent domain count policy or work")
    return True


def _representative(data, spec, budget):
    """Admit raw scalar shapes and reduced, strictly ordered native exponents."""
    budget.charge(1 + spec.weight_a + spec.weight_b)
    policy = records.ConstructionLimits(max_order=spec.order, max_factors=1, max_group_size=spec.order,
                                        max_rows=1, max_columns=1, max_entries=2, max_sites=2 * spec.order,
                                        max_terms=spec.weight_a + spec.weight_b, max_exponent=spec.order)
    _require(_keys(data, ("schema", "kind", "coefficient_field", "orders", "action", "convention",
                          "physical_ordering", "a", "b"))
             and all(_keys(data[k], ("shape", "entries")) for k in ("a", "b")),
             "invalid representative construction fields")
    lift = records.from_dict(data, limits=policy)
    _require(lift.a.orders == (spec.order,) and lift.a.shape == lift.b.shape == (1, 1)
             and records.to_dict(lift) == data, "expected a canonical scalar representative")
    a, b = lift.a.rows[0][0].terms, lift.b.rows[0][0].terms
    _require((len(a), len(b)) == (spec.weight_a, spec.weight_b), "wrong representative weights")
    return a, b


def _partition(spec, groups, covered, population, limits, actions, ranks, cache):
    """Injections into [0, covered) of that same cardinality certify a prefix."""
    def rank(sites, expected):
        if sites not in cache:
            cache[sites] = count_and_rank(order, spec.divisor, len(sites), spec.anchored,
                                          sites, ranks, limits.domain)
        count, position = cache[sites]
        _require(count == expected and 0 <= position < count, "inconsistent support population")
        return position

    order = spec.order
    work = 1 + order.bit_length() + sum(w * (2 + w.bit_length()) for w in (spec.weight_a, spec.weight_b))
    seen = set()
    previous_group = -1
    for group in groups:
        _require(_keys(group, ("construction", "maps")) and type(group["maps"]) is list
                 and 1 <= len(group["maps"]) <= covered - len(seen), "invalid affine group length")
        a, b = _representative(group["construction"], spec, actions)
        previous = -1
        for row in group["maps"]:
            actions.charge(work)
            _require(type(row) is list and len(row) == 4 and all(type(v) is int for v in row),
                     "expected an index, a unit and two shifts")
            index, unit, s, t = row
            _require(previous < index < covered and index not in seen, "duplicate or unordered prefix index")
            if previous < 0:
                _require(previous_group < index and (unit, s, t) == (1 % order, 0, 0),
                         "expected ordered representatives with identity first")
                previous_group = index
            _require(0 <= unit < order and 0 <= s < order and 0 <= t < order and gcd(unit, order) == 1,
                     "invalid affine multiplier or shifts")
            # Rank the two syndrome patterns, not the native A and B columns.
            left = tuple(sorted((-unit * site - s) % order for site, in a))
            right = tuple(sorted((unit * site + t) % order for site, in b))
            i, j = rank(left, population["count_a"]), rank(right, population["count_b"])
            _require(index == i * population["count_b"] + j, "affine image has a different domain index")
            seen.add(index)
            previous = index
    _require(len(seen) == covered, "incomplete affine prefix")


def check_cyclic_cover(spec, receipt, *, limits=CoverLimits()):
    """Verify the claimed prefix, without deciding equivalence between its groups."""
    out = report(spec, limits, inspect=True)
    usage = out["usage"]
    actions, ranks = ArithmeticBudget(limits.affine.max_steps), ArithmeticBudget(limits.max_rank_steps)
    cache = {}
    try:
        if not _header(spec, receipt, limits):
            return {**out, "status": "no_evidence", "reason": "no retained affine cover"}
        count = check_cyclic_count(spec, receipt["count"], limits=limits.domain)
        usage["index_steps"] = count["steps"]
        if count["status"] == "budget_exhausted":
            raise WorkLimitExceeded(count["reason"])
        _require(count["status"] == "checked" and count["size"] == receipt["size"],
                 count["reason"] or "domain population differs from cover size")
        groups = receipt["groups"]
        _partition(spec, groups, receipt["covered"], count, limits, actions, ranks, cache)
        out.update(status="checked", result_status=receipt["status"], size=count["size"],
                   covered=receipt["covered"], complete=receipt["complete"], group_count=len(groups))
    except WorkLimitExceeded as exc:
        out.update(status="budget_exhausted", reason=str(exc))
    except (TypeError, KeyError, ValueError) as exc:
        out.update(reason=str(exc))
    usage.update(affine_steps=actions.used, rank_steps=ranks.used, distinct_supports=len(cache))
    return out


__all__ = ["check_cyclic_cover"]
