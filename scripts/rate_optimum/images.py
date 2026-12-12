"""Check indexed images and count distinct distance strata after the initial screen."""
from collections import Counter

from benchmark_binomial_distance import require
from cyclic_domain.oracle import remainder
from cyclic_rate.oracle import _gcd
from qeclang.constructions.cyclic_domain import CyclicDivisorSpec, build_cyclic_domain
from qeclang.constructions.records import from_dict
from qeclang.experiments.study import _candidate
from rate_screen.oracle import check_maps


def _images(spec, screen, group, evidence):
    """Compose each representative's affine map with each unit substitution."""
    domains = screen["census"]["domains"]
    n = spec.order
    targets = []
    for i, unit, _ in group["maps"]:
        d = int(domains[i]["divisor"], 16)
        domain = build_cyclic_domain(CyclicDivisorSpec(n, d, spec.weight_a, spec.weight_b))
        require(domain.size == evidence["size"] == domains[i]["anchored"], "unit orbit sizes differ")
        targets.append((unit, domain, set()))
    for anchor, assessment in zip(evidence["cover"]["groups"], evidence["assessments"], strict=True):
        code = from_dict(anchor["construction"])
        rows = tuple(tuple(i for i, in m.rows[0][0].terms) for m in (code.a, code.b))
        score = assessment["receipt"]
        require(score["status"] == "exact" and score["k"] >= spec.min_k, "expected exact positive member facts")
        for index, u, a, b in anchor["maps"]:
            left, right = (tuple((u*i+shift) % n for i in row) for row, shift in zip(rows, (a, b), strict=True))
            for unit, target, seen in targets:
                x, y = (tuple(unit*j % n for j in terms) for terms in (left, right))
                rank = target.rank(_candidate(x, y, n))
                require(rank not in seen and (unit != 1 or rank == index), "duplicate or misplaced target rank")
                seen.add(rank)
                s = sum(1 << (-i % n) for i in x)
                t = sum(1 << i for i in y)
                yield (s, t), target.spec.divisor, score["k"], score["distance"]
    require(all(len(seen) == target.size for _, target, seen in targets), "missing target images")


def verify_images(spec, screen, evaluated):
    """Count each ordered pair once, even if several domain ceilings apply."""
    n = spec.order
    modulus = (1 << n) | 1
    ceilings = check_maps(spec, screen)
    classes, active = {}, {}
    for item in screen["census"]["classes"]:
        if item["k"] < max(1, spec.min_k):
            continue
        g = int(item["gcd"], 16)
        classes[g] = min(upper for d, upper in ceilings.items() if not remainder(g, d))
        if classes[g] >= screen["target"]:
            active[g] = item["anchored"]
    words, assignments = {}, {}
    images = 0
    for index, group in enumerate(screen["groups"]):
        if group["verdict"] == "ruled_out":
            continue
        for pair, d, k, distance in _images(spec, screen, group, evaluated[index]):
            images += 1
            for word in pair:
                if word not in words:
                    words[word] = _gcd(modulus, word)
            g = _gcd(words[pair[0]], words[pair[1]])
            require(not remainder(g, d) and 2*(g.bit_length()-1) == k and distance <= classes[g],
                    "transported member violates its exact gcd dimension or distance ceiling")
            require(assignments.setdefault(pair, (g, k, distance)) == (g, k, distance),
                    "overlapping domains assigned incompatible dimensions or distances")
    reached, strata = Counter(), Counter()
    for g, k, distance in assignments.values():
        if g in active:
            reached[g] += 1
            strata[k, distance] += 1
    require(reached == active and sum(reached.values()) == screen["remaining_anchored_pairs"],
            "image coverage differs from the surviving exact gcd classes")
    histogram, unrestricted, counts = Counter(), Counter(), []
    for (k, distance), anchored in sorted(strata.items()):
        # Independent cyclic translations preserve gcd, dimension and distance.
        # Double-count their incidences with the fixed site in each nonempty seed.
        total, rem = divmod(anchored*n*n, spec.weight_a*spec.weight_b)
        require(not rem, "translation incidence count is not integral")
        histogram[str(distance)] += anchored
        unrestricted[str(distance)] += total
        counts.append(dict(k=k, distance=distance, anchored=anchored, total=total))
    require(sum(unrestricted.values()) == screen["remaining_pairs"], "unrestricted survivor population differs")
    return {"images": images, "distinct_anchored_pairs": len(assignments), "duplicate_images": images-len(assignments),
            "overlap_with_rejected": len(assignments)-sum(reached.values()), "surviving_classes": len(reached),
            "survivors_by_dimension_and_distance": counts, "surviving_anchored_histogram": histogram,
            "surviving_total_histogram": unrestricted}
