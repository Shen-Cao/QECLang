# Cyclic affine orbits and checked distance reuse

[Documentation](../../README.md) / [Analysis](../README.md) / [Catalog](README.md)

This operation normalizes a restricted orbit of scalar cyclic lifted-product seeds. It can eliminate repeated descriptions before analysis and provide explicit physical maps for reusing checked evidence. It does not classify arbitrary CSS codes or establish novelty.

## Declared action and physical equations

Over \(R_L=\mathbb F_2[x]/(x^L-1)\), the action is

\[
A'(x)=x^a A(x^u),\qquad B'(x)=x^b B(x^u),\qquad \gcd(u,L)=1.
\]

The same unit \(u\) acts on both seeds; their monomial shifts \(a,b\) are independent. Seed exchange, independent multipliers, and independent inversion of just one seed are outside this action. Coefficients and supports use the existing GF(2) normalization.

`canonical_cyclic` chooses the lexicographically least ordered support pair over this finite action. For each unit, sorted cyclic gaps determine the least translation using a linear rotation comparison; it does not enumerate every pair of shifts. Empty, singleton, or full supports have a unit-independent shortcut. Keys bind the cyclic order, coefficient field, action scope, and canonical supports. `compare_cyclic` compares completed forms and verifies any discovered action directly. Its `different_orbits` result refers only to this declared action. A budget refusal returns `unresolved` without a canonical key or positive action.

For the repository's regular action and ordering,
\(H_X=[A\mid B^*]\), \(H_Z=[B\mid A^*]\), with VV sites first and CC sites second. The exported old-to-new maps are

\[
\begin{array}{ll}
\mathrm{VV}:i\mapsto ui, & \mathrm{CC}:i\mapsto ui-a-b,\\
X\text{ row}:r\mapsto ur-a, & Z\text{ row}:r\mapsto ur-b,
\end{array}
\]

all modulo \(L\), with the CC block offset by \(L\). For example, an original X row has supports \(r+A\) and \(r-B\). The site map sends these to \(ur+uA\) and \(ur-uB-a-b\), exactly the target X row labeled \(ur-a\). The Z identity follows similarly. Unit multiplication makes every coordinate/row map bijective. Thus the relation preserves fixed X/Z sectors and the physical Hamming metric; generator maps are singleton row permutations and require no elimination.

`affine_metric_relation` independently checks both binary lowerings against the regular seed action and verifies every mapped generator. Its minimal `qeclang.css_metric_relation.v1` record binds both physical presentations. [Distance reuse](../../workflows/archive/distance.md) checks that relation again through explicit permutation and generator-space edges; an orbit key alone is not sufficient evidence.

The scope is strictly narrower than general physical permutation equivalence. Exchanging VV/CC blocks while inverting site indices realizes an A/B seed exchange while preserving X/Z equations, yet seed exchange is deliberately outside this normalization. Consequently distinct affine orbits can still describe permutation-equivalent CSS codes. Operational layouts, calibrated noise, and decoder behavior also require their own transported data.

## API and CLI

```python
from qeclang.constructions.cyclic_affine import AffineLimits, canonical_cyclic, compare_cyclic
from qeclang.catalog.affine_relation import AffineRelationLimits, affine_metric_relation

normal = canonical_cyclic(source_lift, limits=AffineLimits(max_steps=100_000))
pair = compare_cyclic(source_lift, target_lift)
if pair["status"] == "matched":
    relation = affine_metric_relation(source_lift, target_lift, pair["action"])
```

The symbolic APIs accept only 1-by-1 seeds over one cyclic factor. Their step, support-count, order, and workspace limits are separate from physical expansion, regular-action comparison, relation-work, and map-index limits. Packed export still has quadratic payload estimates in \(L\); symbolic normalization does not make that materialization free. Hashing, Python object overhead, and wall-clock time are outside the arithmetic proxies.

The CLI accepts construction JSON or a selected saved study trial.
1. Run the [fixed study campaign](#fixed-study-campaign) below once in a
   fresh output directory. Keep its databases for both examples.
2. Check the order-three database exists before running these commands.

```sh
mkdir -p output
test -s output/study-audit/lift_3_random.sqlite || exit 1
qeclang orbit output/study-audit/lift_3_random.sqlite --source-trial 0
qeclang orbit output/study-audit/lift_3_random.sqlite \
  output/study-audit/lift_3_random.sqlite --source-trial 0 --target-trial 1 \
  --emit-relation > output/cyclic-relation.json
```

`--emit-construction` on one input emits the normalized construction. For `--emit-relation`, the CLI shares its symbolic allowance between action discovery and the exporter's independent action check. Physical quotas remain separate. A resulting relation may be supplied to `archive reuse-distance` only with its actual source/target presentations and a checked archived distance premise.

## Fixed study campaign

```sh
mkdir -p output
test ! -e output/study-audit || exit 1
python scripts/benchmark_study_audit.py --output-dir output/study-audit \
  > output/study-audit.jsonl
python scripts/benchmark_cyclic_orbits.py --study-dir output/study-audit \
  > output/cyclic-orbits.jsonl
```

The first command requires a fresh directory. The second reads exactly the [predeclared M4 campaign](../../experiments/search/audit.md): 39 trials from seven studies, without modifying the databases. Exact-description caching leaves 28 constructions. Anchor selection is the first occurrence in the fixed study/trial order, before assessing distance; no case or anchor is selected for a favorable result.

The driver independently enumerates all allowed affine actions for these small orders to check each canonical support tuple. It also reruns M4's finite-span/support oracle to validate direct and reused distance intervals. Both oracle costs are outside the analysis/recognition budgets. Direct assessment is performed once per distinct description, so ordinary caching is already part of the baseline.

For each completed orbit, the reuse path performs a fresh anchor assessment. Positive-logical anchors are explicitly published to an in-memory evidence archive. Each non-anchor description undergoes action discovery, physical export, an extra independent map check, archive reconstruction, workflow execution, and independent inspection. Repeated trial descriptions reuse their existing result. Zero-logical relations are checked separately and never receive finite distance claims. Pair discovery repeats normalization rather than treating cached key equality as a physical proof.

## Observed counts and costs

The package and driver are recoverable from commit `dbed10a`. The run used source hash `1a4c8a85ccdb3d06c742a3a125c0dd46e72381058cda8f8688d0be7cc4621930` and driver hash `9bc04e78c720c00296ccc27f7c4ffb644f8bf9e508eb0c83eea7a506ceb87db4`, under CPython 3.12.12. All original database hashes remained unchanged.

| L | Canonical A support | Canonical B support | Trials | Descriptions | k | Checked distance |
|---|---|---|---:|---:|---:|---:|
| 3 | `{0,1}` | `{0,1}` | 12 | 5 | 2 | 2 |
| 5 | `{0,1}` | `{0,1}` | 6 | 5 | 2 | 2 |
| 5 | `{0,1}` | `{0,2}` | 6 | 5 | 2 | 3 |
| 7 | `{0,1}` | `{0,1}` | 3 | 2 | 2 | 2 |
| 7 | `{0,1}` | `{0,2}` | 4 | 4 | 2 | 3 |
| 7 | `{0,1}` | `{0,3}` | 5 | 4 | 2 | 3 |
| 5 | `{0}` | `{0}` | 3 | 3 | 0 | undefined |

All 28 descriptions normalized to **seven restricted orbits**, independently confirmed by 4,330 exhaustive small-action checks. The 25 positive-logical descriptions used six anchor assessments and 19 checked distance reuses. The three zero-logical descriptions used one anchor and two checked relations, without finite-distance archives. All reused exact distances agreed with the finite-set oracle. Six archive bundles retained 104,564 canonical bytes.

Grouping reported 3,701 symbolic steps; the subsequent pair-discovery calls reported another 6,235. All 21 physical relations passed an extra independent generator check and carried 444 singleton coefficient indices in total. Physical export rechecks the symbolic action and both regular lowerings under its own declared limits; a canonicalization count alone does not describe that work.

Across all descriptions, direct assessment produced and verified 56 rank records and 50 initial logical witnesses, with 100 exclusion attempts and 10,590 exclusion-production units. Anchor assessment used 14 rank records, 12 initial witnesses, 24 exclusion attempts, and 2,652 production units. Reuse performed no new distance enumeration, exclusion production, or logical-basis preparation, but still consumed 4,628 exclusion-verification units and 7,980 interval-transport units during execution. Independent inspection consumed another 2,314 and 7,980 respectively. These counters have different meanings and are not interchangeable measures of cost.

The following are aggregate timings from one fixed-order, in-process run, not repeated performance estimates:

| Timed stage | Aggregate ms |
|---|---:|
| Shared preparation of 28 packed targets | 7.2 |
| Direct assessment of those 28 descriptions | 471.3 |
| Orbit normalization and pair-action discovery | 6.6 |
| Fresh anchor materialization and assessment | 106.1 |
| Physical export and extra map checks | 20.8 |
| Anchor archive publication | 80.6 |
| Archive reconstruction for 19 targets | 324.2 |
| Reuse execution | 245.9 |
| Independent inspection of reused runs | 132.4 |

Starting from the common prepared inputs, the orbit path totaled about **916.5 ms**, versus **471.3 ms** for direct assessment. It was slower on these tiny cases despite producing fewer new proofs. The orbit path additionally publishes and retrieves archival records; the direct path returns checked assessments without publication. Both totals exclude initial database reading/hashing, module imports, external oracle validation, final JSON output, and shared target preparation. Physical export's internal rematerialization and anchor preparation are included in the orbit path. Timing order and warm caches may affect these observations; no generic speedup follows.

A zero-symbolic-step control returned `unresolved`, with no canonical key or action. No ordinary case failed or exhausted its declared limits. The JSONL retains full policies, outcomes, timings, source/script identities, proof relations, reuse records, and failures if they occur. Distinct orbit keys, a capped refusal, or absence from this finite corpus must never be promoted to general code inequivalence or novelty.
