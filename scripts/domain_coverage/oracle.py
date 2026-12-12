"""Independent finite-member and raw row checks of representative transport."""
from collections import Counter
from hashlib import sha256
from itertools import product

from benchmark_binomial_distance import require
from checked_study_oracle import affine_minimum
from domain_optimum.oracle import census
from qeclang.catalog.affine_relation import AffineRelationLimits, affine_metric_relation
from qeclang.constructions.cyclic_domain import build_cyclic_domain
from qeclang.constructions.records import canonical_json, fingerprint, from_dict


PHYSICAL = AffineRelationLimits(max_axis=126, max_matrix_bits=64_000)


def finite(inputs, result):
    literal = census(inputs)
    (order, *_), left, right = inputs
    require(result["size"] == result["covered"] == literal["size"], "incorrect finite population")
    classes = {}
    for index, (s, t) in enumerate(product(left, right)):
        key = affine_minimum(order, [tuple(-j % order for j in s), t])
        classes.setdefault(tuple(map(tuple, key)), []).append(index)
    groups = result["cover"]["groups"]
    require([[m[0] for m in group["maps"]] for group in groups] == list(classes.values()),
            "grouping differs from literal unit and shift minimization")
    for group in groups:
        members = [literal["members"][i] for i, *_ in group["maps"]]
        require(fingerprint(from_dict(group["construction"])) == members[0]["source"],
                "anchor does not match the indexed native construction")
        require(len({(m["k"], m["distance"]) for m in members}) == 1, "physical rank or distance varies in a group")
    expected = literal["distances"].copy()
    require(expected.pop("no_logicals", 0) == result["zero_members"] and expected == result["histogram"],
            "weighted histogram differs from native membership and distance census")
    verdict = {"finite": "optimal", "no_logicals": "no_logicals", "empty": "empty"}[literal["population"]]
    require(result["status"] == verdict and result["maximum"] == literal["maximum"], "domain maximum differs")
    if expected:
        best = literal["members"][result["best_index"]]
        require(best["source"] == result["best_source"] and best["distance"] == literal["maximum"],
                "chosen witness does not attain the physical maximum")
    return literal


def a2_rows(spec, result):
    """Expand all 900 maps with the original X/Z check and qubit labels."""
    domain = build_cyclic_domain(spec)
    groups = result["cover"]["groups"]
    require(domain.size == result["size"] == result["covered"] == 900 and
            [len(g["maps"]) for g in groups] == [75]*12, "unexpected A2 domain size or groups")
    seen, digest = set(), sha256()
    dimensions = Counter()
    for group in groups:
        root = group["maps"][0][0]
        source = domain.select(root)
        require(source == from_dict(group["construction"]), "anchor does not reconstruct by rank")
        for index, unit, a, b in group["maps"]:
            require(index not in seen, "duplicate affine image")
            seen.add(index)
            target = domain.select(index)
            action = {"unit": unit, "shift_a": a, "shift_b": b}
            relation = affine_metric_relation(source, target, action, limits=PHYSICAL)
            code = target.lower(max_bits=PHYSICAL.max_matrix_bits, max_sites=PHYSICAL.max_axis, max_blocks=4)
            dimensions[str(code.k)] += 1
            digest.update((canonical_json([root, index, relation]) + "\n").encode())
    require(seen == set(range(900)) and dimensions == {"28": 900}, "A2 rank or coverage differs")
    require(result["maximum"] == 8 and result["status"] == "optimal", "A2 population maximum did not close")
    return {"maps": len(seen), "generator_equations": 2*spec.order*len(seen), "logical_dimensions": dimensions,
            "relation_sha256": digest.hexdigest()}
