"""Composition rules for verified scalar cyclic facts in topological program order."""
from qeclang.algebra.polynomial import WorkLimitExceeded
from qeclang.constructions.records import fingerprint
from ..budget import BudgetExceeded
from ..json_input import canonical_json
from ..lift_inspection import InspectionQuota
from ..relations import RelationError
from .payload import CLAIM_SCHEMA, validate_claim
from .physical import PHYSICAL_OPS, physical_bounds
from .proofs import verify_import


class _VerificationLimit(BudgetExceeded):
    def __init__(self, reason):
        self.detail = {"resource": "cyclic_verification"}
        Exception.__init__(self, reason)


def _parameters(value, copies=1):
    return {key: value[key] * copies for key in ("n", "rank_x", "rank_z", "k")}


def _claim(source, parameters, lower, upper):
    status = "no_logicals" if not parameters["k"] else "exact" if lower == upper else "bounded"
    result = dict(schema=CLAIM_SCHEMA, source=source, **parameters, status=status,
                  lower_bound=lower, upper_bound=upper, distance=lower if status == "exact" else None)
    validate_claim(result)
    return result


def _check_subject(lift, parameters):
    # Nominal typing requires the exact lift node on which the premise was
    # checked. No derived rule needs to sort and hash its seed supports again.
    if (lift.a.shape != (1, 1) or lift.b.shape != (1, 1) or len(lift.a.orders) != 1
            or parameters["n"] != lift.n):
        raise ValueError("cyclic premise belongs to a different scalar construction")


def _intersection(lift, left, right):
    _check_subject(lift, left)
    if left["source"] != right["source"] or _parameters(left) != _parameters(right):
        raise ValueError("cyclic intervals have different sources or parameters")
    if not left["k"]:
        return dict(left)
    lower = max(left["lower_bound"], right["lower_bound"])
    upper = min(left["upper_bound"], right["upper_bound"])
    if lower > upper:
        raise ValueError("verified cyclic intervals do not intersect")
    return _claim(left["source"], _parameters(left), lower, upper)


def _elementary(lift, meter):
    """A monomial supplies a permutation block in each check matrix."""
    if lift.a.shape != (1, 1) or lift.b.shape != (1, 1) or len(lift.a.orders) != 1:
        raise ValueError("elementary rules require a scalar cyclic lift")
    counts = tuple(len(seed.rows[0][0].terms) for seed in (lift.a, lift.b))
    terms = sum(counts)
    if hasattr(meter.limits, "artifacts"):
        if terms > min(meter.limits.max_symbolic_terms, meter.limits.artifacts.max_lift_terms):
            raise InspectionQuota("elementary cyclic inputs exceed symbolic term limits")
    else:
        meter.bound("symbolic_terms", terms)
    meter.charge("cyclic_algebra_steps", 1 + terms)
    if 1 in counts:
        rank, distance = lift.a.orders[0], None
    elif not terms:
        rank, distance = 0, 1
    else:
        raise ValueError("elementary distance requires a monomial seed or two empty seeds")
    facts = dict(n=lift.n, k=lift.n - 2 * rank, rank_x=rank, rank_z=rank)
    return _claim(fingerprint(lift), facts, distance, distance)


def _transport(parent, child, claim, node, meter):
    """The second input is the direct result of a mandatory checked component edge."""
    _check_subject(child, claim)
    edge = meter.components.get(node.inputs[1])
    if not edge or edge[0] != node.inputs[0]:
        raise ValueError("cyclic transport requires the checked component edge")
    _, source, child_source, copies = edge
    if parent.n != copies * child.n or child_source != claim["source"]:
        raise ValueError("cyclic distance differs from the verified component")
    return _claim(source, _parameters(claim, copies),
                  claim["lower_bound"], claim["upper_bound"])


def _derive(node, args, params, meter):
    op = node.op
    if op == "lift.cyclic_elementary":
        return _elementary(args[0], meter)
    if op == "lift.import_cyclic_chart":
        return verify_import(op, args[0], params["certificate"], None,
                             meter.limits, meter.remaining, meter.charge)
    if op == "lift.cyclic_intersection":
        return _intersection(*args)
    if op == "lift.cyclic_transport":
        return _transport(*args, node, meter)
    if op in PHYSICAL_OPS:
        lift, prior, css, proof = args
        _check_subject(lift, prior)
        lo, hi = physical_bounds(node, prior, css, proof, meter)
        return _claim(prior["source"], _parameters(prior), lo, hi)

    lift, premise = args
    _check_subject(lift, premise["claim"])
    source, facts = premise["source"], _parameters(premise["claim"])
    if op == "lift.cyclic_from_binomial":
        distance = premise["claim"]["distance"]
        return _claim(source, facts, distance, distance)
    if op == "lift.cyclic_chart_distance":
        if not facts["k"]:
            return _claim(source, facts, None, None)
        sector = premise["sectors"]["z"]
        weight = sum(int(sector[name], 16).bit_count() for name in ("t_prime", "s_prime"))
        return _claim(source, facts, 1, weight)
    lo, hi = verify_import(op, lift, premise, params["record"],
                           meter.limits, meter.remaining, meter.charge)
    return _claim(source, facts, lo, hi)


def execute_cyclic(node, args, params, ledger):
    if node.op == "lift.cyclic_transport" or node.op in PHYSICAL_OPS:
        ledger.charge("transports", 1)
    try:
        return _derive(node, args, params, ledger)
    except WorkLimitExceeded as exc:
        raise _VerificationLimit(str(exc)) from exc
    except ValueError as exc:
        raise RelationError(str(exc)) from exc


def instance_claim(op, value):
    if op == "lift.import_cyclic_chart":
        return dict(scope="instance", predicate="logical_dimension", source=value["source"],
                    method=op, value=value["claim"]["k"], **value["claim"])
    return dict(scope="instance", predicate="cyclic_distance", method=op, sector="pauli",
                value=value["distance"], **{k: v for k, v in value.items() if k != "schema"})


def inspect_cyclic(node, args, refs, value, key, reader):
    """Recheck every instruction, even if its output digest has already appeared."""
    if node.op.startswith("lift.import_cyclic_"):
        reader.charge("certificates")
    if node.op == "lift.cyclic_transport" or node.op in PHYSICAL_OPS:
        reader.charge("relation_checks")
    if node.op in PHYSICAL_OPS:
        checked = (reader.checked_exclusions if node.op == "lift.cyclic_exclusion"
                   else reader.checked_intervals)
        if refs[3] not in checked:
            raise ValueError("cyclic distance requires verified physical evidence")
    try:
        expected = _derive(node, args, node.params, reader)
    except WorkLimitExceeded as exc:
        raise InspectionQuota(str(exc)) from exc
    if canonical_json(expected) != canonical_json(value):
        raise ValueError("cyclic workflow artifact differs from its checked premises")
    fact = instance_claim(node.op, expected)
    if node.op == "lift.cyclic_transport":
        fact.update(copies=args[0].n // args[1].n, component_source=args[2]["source"])
    if node.op in PHYSICAL_OPS:
        fact.update(physical_sector=args[3]["sector"], physical_source=args[3]["source"])
    return dict(**fact, node=node.id, evidence=key, premises=refs, premise_nodes=list(node.inputs))
