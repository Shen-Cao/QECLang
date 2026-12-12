"""Group an ascending prefix of a cyclic divisor domain by verified affine maps."""
from dataclasses import replace

from qeclang.algebra.polynomial import WorkLimitExceeded
from ..cyclic_affine import canonical_cyclic
from ..cyclic_domain import build_cyclic_domain
from ..records import to_dict
from .model import CoverLimits, report


def _relative(anchor, member, order):
    """Map the actual anchor to the member via their common normal form."""
    inverse = pow(member["unit"], -1, order)
    return (inverse * anchor["unit"] % order,
            inverse * (anchor["shift_a"] - member["shift_a"]) % order,
            inverse * (anchor["shift_b"] - member["shift_b"]) % order)


def _check_image(construction, member, order, unit, shift_a, shift_b):
    for name, target, shift in (("a", member.a, shift_a), ("b", member.b, shift_b)):
        source = construction[name]["entries"][0][0]
        terms = target.rows[0][0].terms
        if len(source) != len(terms) or any(((unit*x + shift) % order,) not in terms for x, in source):
            raise ArithmeticError("composed action did not reproduce the original cyclic member")


def _prefix(out, domain, limits):
    spec = domain.spec
    terms = spec.weight_a + spec.weight_b
    usage = out["usage"]
    anchors = {}

    def charge(amount):
        if amount > limits.affine.max_steps - usage["affine_steps"]:
            raise WorkLimitExceeded("cover arithmetic exceeds affine max_steps")
        usage["affine_steps"] += amount

    if not limits.max_groups and domain.size:
        raise WorkLimitExceeded("cyclic cover exceeds max_groups")
    for index in range(min(domain.size, limits.max_members)):
        charge(terms + 1)
        member = domain.select(index)
        policy = replace(limits.affine, max_steps=limits.affine.max_steps - usage["affine_steps"])
        normal = canonical_cyclic(member, limits=policy)
        charge(normal["steps"])
        if normal["status"] != "canonical":
            raise WorkLimitExceeded(normal["reason"])
        charge(terms + 1)
        supports = normal["canonical_supports"]
        key = tuple(supports["a"]), tuple(supports["b"])
        if key not in anchors:
            if len(anchors) >= limits.max_groups:
                raise WorkLimitExceeded("cyclic cover exceeds max_groups")
            # The ambient normal form can fail the prescribed divisor. Keep
            # the first indexed member and its map to the normal form instead.
            charge(terms + 1)
            group = {"construction": to_dict(member), "maps": [[index, 1 % spec.order, 0, 0]]}
            anchors[key] = normal["action"], group
            out["groups"].append(group)
        else:
            anchor, group = anchors[key]
            charge(2 * spec.order.bit_length() + 3)
            action = _relative(anchor, normal["action"], spec.order)
            charge(terms + 1)
            _check_image(group["construction"], member, spec.order, *action)
            group["maps"].append([index, *action])
        out["covered"] += 1
    if out["covered"] < domain.size:
        raise WorkLimitExceeded("cyclic cover exceeds max_members")


def cover_cyclic_domain(spec, *, limits=CoverLimits()):
    """Emit ordered, in-domain representatives and actions on a contiguous prefix.

    Index preparation has its own policy. The shared affine ledger pays for
    selection, normalization, tuple keys and representative or image visits.
    An inverse costs twice the order bit length plus three composition units.
    On a late refusal only fully mapped members count toward coverage.
    """
    out = report(spec, limits)
    try:
        domain = build_cyclic_domain(spec, limits=limits.domain)
    except WorkLimitExceeded as exc:
        return {**out, "status": "budget_exhausted", "reason": str(exc)}
    except ValueError as exc:
        return {**out, "status": "invalid_record", "reason": str(exc)}
    out.update(count=domain.summary(), size=domain.size)
    out["usage"]["index_steps"] = domain.steps
    try:
        _prefix(out, domain, limits)
    except WorkLimitExceeded as exc:
        return {**out, "status": "partial", "reason": str(exc)}
    return {**out, "status": "complete", "complete": True}
