# Checking domain-wide distance ceilings

[Documentation](../../README.md) / [Constructions](../README.md) / [Divisor domains](README.md)

For a target of at least four, the [conditional bound](distance.md) ruled out 288 of the 388 small domains containing a positive-dimensional member. The experiment computed the true distance of every such member in the census. No bound excluded an attainable distance.

## Population and physical checks

The sweep covers all 1,618 [small specifications](validation.md) through cyclic order six. Of these, 1,068 domains were empty and 162 contained only codes with zero logical dimension. Both categories are excluded from the rejection comparison. There were 9,611 pair positions, including 4,923 with zero logical dimension. One presentation can appear in multiple domains.

For the other 4,688 positions the physical oracle explicitly constructed the stabilizer spans, enumerated finite supports in both sectors and found the minimum weight outside each span at zero syndrome. The distance distribution was 598 at one, 2,358 at two, 1,556 at three and 176 at four. A domain word was available at 4,460 positions. It attained the actual distance at 854 and supplied a larger upper bound at 3,606. The other 228 had no bound from this rule.

Each available word was materialized and checked independently on the member. The oracle also classified both possible block placements.

| VV placement | CC placement | Positions |
|---|---|---:|
| Logical | Logical | 2,546 |
| Logical | Stabilizer | 685 |
| Stabilizer | Logical | 685 |
| Logical | Detectable | 272 |
| Detectable | Logical | 272 |

The last two rows occur with the separate empty-seed rule. For the common annihilator construction, both placements are closed. The 685 cases requiring the second block demonstrate why always returning the first placement would be unsound.

## Domains containing published inputs

Each specification uses the Z chart divisor, both native weights and an anchor in each nonempty support, as in the [rank and selection study](validation.md). The receipt asserts one upper bound throughout the domain. The last column comes from the [separate portfolio experiment](../cyclic/distance/portfolio_validation.md) on one particular input.

| Domain | Common upper | Additional Gray words | Producer steps | Reader steps | Published member's checked interval |
|---|---:|---:|---:|---:|---:|
| A1 | 56 | 8,191 | 8,439 | 199 | [12,38] |
| A2 | 22 | 8,191 | 8,323 | 113 | [8,8] |
| A3 | 8 | 0 | 41 | 37 | [8,8] |
| A4 | 23 | 0 | 70 | 49 | [9,9] |
| A5 | 42 | 15 | 193 | 139 | [13,19] |
| A6 | 18 | 0 | 487 | 495 | [15,15] |

A2 improved from its initial cofactor weight 30 to 22. A3, A4 and A6 have binomial effective divisors. On the repeated-root control at order 512, the cofactor alone rules out distance three. The first, middle and last indexed members each admitted the physical weight-two witness.

## Reproduction

```sh
mkdir -p output
PYTHONPATH=src python scripts/benchmark_divisor_bound.py > output/divisor-bound.jsonl
```

The frozen run at `9089bbc` passed all census specifications, six published cases, the repeated-root control and eight alteration or quota controls on CPython 3.12.12. The domain-bound calculation disabled physical lowering. Separate physical references checked original-site membership, syndromes, weights and odd overlap. Large cases used binary rank and membership tests without an exhaustive distance search.

## Recount the census

Run with assertions enabled after the full generation command. The
original JSONL SHA-256 was
`e87b04644077b876dc64b3fa787328f7d7747c88addfd445f08c9774ce17a3b0`.
Preserve new digests separately because the runtime and timings can vary.
The following check counts domains, independently enumerating the monic
divisors of each binary polynomial and both anchoring policies.

```sh
python -IBS - <<'PY'
from collections import Counter
from pathlib import Path
import json

def divides(n, d):
    r = (1 << n) | 1
    while r.bit_length() >= d.bit_length():
        r ^= d << (r.bit_length() - d.bit_length())
    return r == 0

def integer(x):
    return type(x) is int and x >= 0

rows = list(map(json.loads, Path("output/divisor-bound.jsonl").read_bytes().splitlines()))
p, *cases, end = rows
assert p["kind"] == "protocol" and end["kind"] == "summary"
assert p["smoke"] is False and integer(p["target"]) and p["target"] == 4
assert all(integer(n) for n in p["census_orders"])
assert p["census_orders"] == list(range(1, 7)) and len(p["scripts"]) == 8
for r in rows:
    assert r["schema"] == "qeclang.divisor_bound_campaign.v1"
    assert (r["scripts"], r["runtime"]) == (p["scripts"], p["runtime"])
assert end["valid_campaign"] is True and end["source_stable"] is True and end["failed"] == []
assert all(integer(v) for v in end["counts"].values())
assert Counter(r["kind"] for r in cases) == end["counts"] == dict(
    census=1618, control=8, published=6, repeated_root=1)
remaining = {(n, hex(d), a, b, flag)
             for n in range(1, 7) for d in range(1, 2 << n) if divides(n, d)
             for a in range(n+1) for b in range(n+1) for flag in (False, True)}
groups, totals, excluded = Counter(), Counter(), 0
for r in cases:
    if r["kind"] != "census":
        continue
    s, x, i = r["spec"], r["result"], r["inspection"]
    for spec in (s, x["spec"], i["spec"]):
        assert spec == s and type(spec["anchored"]) is bool
        assert all(integer(spec[k]) for k in ("order", "weight_a", "weight_b"))
    remaining.remove((s["order"], s["divisor"], s["weight_a"], s["weight_b"], s["anchored"]))
    assert r["status"] == "checked" and integer(x["target"]) and x["target"] == 4
    assert i["verdict"] == x["verdict"]
    if i["status"] == "checked":
        assert x["status"] == "bounded" and integer(i["target"]) and i["target"] == 4
        u = x["upper_bound"]
        assert integer(u) and integer(i["upper_bound"])
        assert 0 < u == i["upper_bound"] == int(i["word"], 16).bit_count()
        assert i["word"] == x["word"]
        assert x["verdict"] == ("ruled_out" if u < 4 else "unresolved")
    else:
        assert i["status"] == "no_evidence" and x["status"] == "unavailable"
        assert i["target"] is None and i["verdict"] is None
    counts = r["counts"]
    for c in (counts, r["distances"]):
        assert type(c) is dict and all(integer(v) and v > 0 for v in c.values())
    totals.update(counts)
    m, zero = counts.get("members", 0), counts.get("no_logicals", 0)
    assert m >= zero and m - zero == sum(r["distances"].values())
    groups[i["status"], 0 if not m else 1 if m == zero else 2] += 1
    excluded += m > zero and x["verdict"] == "ruled_out"
assert not remaining
table = [[groups[s, j] for j in range(3)] for s in ("checked", "no_evidence")]
assert table == [[1068, 36, 370], [0, 126, 18]]
for field in ("counts", "domains"):
    assert all(integer(v) for v in end["census"][field].values())
assert dict(totals) == end["census"]["counts"]
assert end["census"]["domains"] == dict(bounded=1474, unavailable=144, empty=1068,
                                        only_zero_dimension=162, nonvacuous_rejections=288)
positive = sum(row[2] for row in table)
assert positive == 1618 - 1068 - 162 == 388 and excluded == 288
print(table, positive, excluded)
PY
```

All 1,618 census rows passed the campaign check. The inner inspection
has 1,474 checked bounds and 144 cases with no evidence. Its two rows above
count empty, zero-dimension-only and positive-dimension domains in order.
Removing 1,068 empty and 162 zero-only domains leaves 388, including 18
without evidence. Filtering on an inner checked status first would retain
only 370. The 288 exclusions count only domains with positive-dimensional
members. Recounting does not repeat the physical distance searches.
