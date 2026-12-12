"""Exercise both directions of each unit map on sampled ranked construction records."""
from benchmark_binomial_distance import require
from qeclang.analysis.certificates import LogicalWitness, verify_css_logical
from qeclang.analysis.cyclic_quotient import certify_cyclic_quotient
from qeclang.analysis.cyclic_quotient.logical_check import check_cyclic_logical
from qeclang.analysis.divisor_bound import materialize_divisor_bound
from qeclang.catalog.affine_relation import AffineRelationLimits, affine_metric_relation
from qeclang.constructions.cyclic_domain import CyclicDivisorSpec, build_cyclic_domain
from qeclang.constructions.records import digest
from qeclang.experiments.study import _candidate


PHYSICAL = AffineRelationLimits(max_axis=126, max_matrix_bits=64_000)


def _map_witness(source, target, representative, group, unit):
    action = {"unit": unit, "shift_a": 0, "shift_b": 0}
    relation = affine_metric_relation(source, target, action, limits=PHYSICAL)
    left, right = (c.lower(max_bits=PHYSICAL.max_matrix_bits, max_sites=PHYSICAL.max_axis, max_blocks=4)
                   for c in (source, target))
    ranks = (left.hx.rank(), left.hz.rank())
    require(ranks == (right.hx.rank(), right.hz.rank()), "unit action changed physical ranks")
    chart = certify_cyclic_quotient(source)
    require(chart["status"] == "certified" and chart["k"] == source.n-sum(ranks) > 0,
            "sampled member has incompatible dimension")
    witness = materialize_divisor_bound(representative, group["bound"], source, chart["certificate"])
    check = check_cyclic_logical(source, witness)
    require(check["status"] == "checked" and check["weight"] == group["upper_bound"],
            "representative witness did not attain the bound")

    def moved(sites):
        return sum(1 << relation["permutation"][i] for i in sites)

    physical = LogicalWitness("z", moved(witness["operator"]), moved(witness["dual"]), check["weight"])
    require(verify_css_logical(right, physical), "transported operator or dual failed on target checks")
    return {"rank_x": ranks[0], "rank_z": ranks[1], "k": chart["k"], "weight": physical.weight,
            "operator": hex(physical.operator), "dual": hex(physical.dual), "relation_sha256": digest(relation)}


def samples(spec, result):
    """Take first, middle and last in each target domain, then recover original indices."""
    rows = []
    for group in result["groups"]:
        representative = CyclicDivisorSpec.from_dict(group["representative"])
        base = build_cyclic_domain(representative)
        for i, unit, inverse in group["maps"]:
            target = result["census"]["domains"][i]
            target_spec = CyclicDivisorSpec(spec.order, int(target["divisor"], 16), spec.weight_a, spec.weight_b)
            image = base if target_spec == representative else build_cyclic_domain(target_spec)
            require(image.size == target["anchored"] == base.size, "different populations on a unit orbit")
            for index in sorted({0, image.size//2, image.size-1}):
                lift = image.select(index)
                left, right = (tuple(sorted(inverse*j % spec.order for j, in m.rows[0][0].terms))
                               for m in (lift.a, lift.b))
                source = _candidate(left, right, spec.order)
                original = base.rank(source)
                require(base.select(original) == source, "inverse image failed to reconstruct by rank")
                checked = _map_witness(source, lift, representative, group, unit)
                rows.append({"domain": i, "index": index, "representative_index": original, **checked})
    return rows
