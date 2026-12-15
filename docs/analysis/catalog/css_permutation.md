# Bounded search for a CSS qubit permutation

[Documentation](../../README.md) / [Analysis](../README.md) / [Catalog](README.md)

`find_css_permutation(source, target)` searches for a physical qubit permutation that makes the X row spaces equal and, separately, makes the Z row spaces equal. Generator order, dependencies, and zero rows may differ. Its scope is positive binary CSS presentations with fixed X/Z labels. It does not search local Clifford transformations, exchange sectors, classify general stabilizer or subsystem codes, or establish novelty.

```python
from qeclang.catalog.references import build_reference
from qeclang.catalog.permutation import PermutationLimits, find_css_permutation
from qeclang.transforms import permute_qubits
from qeclang.workflow.row_equivalence import verify_row_equivalence

source = build_reference("steane")
target = permute_qubits(build_reference("steane_redundant"), [1, 0, 2, 3, 4, 5, 6])
result = find_css_permutation(source, target,
    limits=PermutationLimits(max_nodes=10_000, max_steps=1_000_000))
assert result["status"] == "verified"
verify_row_equivalence(permute_qubits(source, result["permutation"]),
                       target, result["maps"])
```

The returned permutation maps old source site \(i\) to target site `permutation[i]`. The four generator maps index the **permuted original source generators**, not a reduced basis. They certify both directions of X and Z row-space inclusion. A different valid permutation from a planted one is acceptable: a code may have automorphisms.

## Search and evidence contracts

The routine first checks physical width and sector ranks, then fixed-coordinate row-space equality. Further invariant screening uses the sum of the two row spaces and zero/equal-column classes. A bounded deterministic search compares exact projected row spaces under partial site assignments. It never treats the weights or degrees of an arbitrary generator presentation as invariants of the code.

| Status | Meaning |
|---|---|
| `verified` | A permutation and two-way generator maps passed explicit relation checks |
| `inequivalent` | A sound invariant differs, or the bounded search completed with no matching permutation |
| `unresolved` | A resource limit prevented a decision; no verified permutation or maps are returned |

`complete_in_scope` distinguishes decisions from abstentions. `exhaustive=True` identifies a completed negative search; an invariant-based negative decision does not need an exhaustive traversal. A generic negative result trusts the search implementation and its pruning rules. The API does not emit a kernel-formalized proof or a portable replay transcript for every explored branch.

The defaults are 10,000 search nodes, 1,000,000 arithmetic/proof proxy steps, axis 64, 1,000,000 bits each for matrix and map workspace estimates, and 100,000 map indices. A node counts a nonempty partial assignment attempt, including pruned attempts. Fixed-coordinate fast paths may use zero nodes. The counters include tracked generator-map production and checking; hashing, Python object overhead, and arbitrary-precision bit-operation costs are outside these proxies. They do not bound elapsed time or total allocation. Limits apply separately to each call.

Coordinate invariants are an established approach to code equivalence. For example, [Sendrier's support-splitting algorithm](https://www.paris.inria.fr/secret/PUBLICATIONS/RESUMES/Sendrier00.html) constructs coordinate signatures for classical linear codes. This implementation uses its own bounded projected-row-space search; it is not an implementation of that algorithm and inherits no general polynomial-time guarantee from it. Symmetric or difficult instances may exhaust the declared budget.

A verified result proves a mathematical code relation, not equality of Tanner graphs, measurement costs, or decoder performance. To transport an interval through the existing workflow operations, retain the intermediate permuted source: check a permutation edge to that presentation, then a generator-space edge to the target. A permutation alone need not reproduce the target's ordered checks after generator changes.

## Reproducible synthetic evaluation

```sh
mkdir -p output
python scripts/benchmark_css_permutation.py > output/css_permutation_evaluation.jsonl
```

The default protocol uses ten reference cases and three fixed transformation seeds, `104729`, `130363`, and `155921`. These seeds are separate from the solver's unit-test fixtures. The code families themselves are public, reused reference cases; this is not a held-out family discovery task, a learned-policy evaluation, or evidence of out-of-distribution generalization.

For each positive pair, the script applies a seeded physical permutation, invertible row additions, a row shuffle, and two appended dependent/zero rows in each sector. It verifies the resulting planted relation during setup. The unknown-permutation routine receives only the two codes, without the planted map, transformation seed, or oracle evidence. The planted map is retained in the output for reproducibility; acceptance depends on checking the returned map, not on equality to the planted one.

The baseline is a singleton `ReferenceIndex` containing the source, queried on the target in fixed coordinates. Its index construction occurs outside the timed lookup. This baseline answers a narrower question: `no_match_in_scope` is not a mistaken negative for the broader permutation problem. It can still match re-presentations related by an automorphism or generator changes alone.

The negative suite has three pairs, each re-presented with the same three seeds:

* Two `n=4,k=2` codes have different weights for their rank-one X spaces: four versus two. Rank-one evidence makes this a row-space invariant, rather than an unsupported comparison of arbitrary generator weights.
* The two three-qubit repetition orientations have different X/Z ranks. A sector exchange would relate them, but this routine preserves sector labels.
* `toric_2` and `CSSCode(toric_2.hx, toric_2.hx)` have `n=8,k=2` and both sector ranks equal to three. The dimension of the intersection of their X/Z spaces is two versus three. That dimension is invariant under a common physical permutation.

Native rank certificates verify the negative invariant data before measurement; the output includes those certificates and both presentations. These negatives are deliberately selected invariant challenges. They are not random inequivalent codes, and their quick rejection does not measure difficult exhaustive negative searches.

Two additional positive cases force abstention, using a Steane transposition that does not match in fixed coordinates. One allows zero search nodes; the other allows zero work steps. The script requires an unresolved outcome for these particular protocol cases and retains the actual counters and reason.

## Observed campaign

The default campaign completed under source hash `1430fc46a0c776c54e2b900db0a2807847ee910a7559911100d4864e5a9f3a3a`, using CPython 3.12.12. Each case had one extra warmup and three measured repetitions; the two timed scopes were shuffled per repetition. All independently checked results were stable across repetitions.

| Source case | Positive pairs | Fixed-site matches | Verified permutation matches | Maximum search nodes | Maximum proxy steps |
|---|---:|---:|---:|---:|---:|
| Steane | 3 | 0 | 3 | 12 | 2,080 |
| Shor | 3 | 0 | 3 | 17 | 3,901 |
| Toric, side two | 3 | 0 | 3 | 18 | 2,821 |
| Toric, side three | 3 | 0 | 3 | 1,217 | 303,614 |
| Open HGP, lengths two and three | 3 | 0 | 3 | 34 | 4,484 |
| Cyclic bicycle, order three | 3 | 1 | 3 | 9 | 1,339 |
| Z-check repetition | 3 | 3 | 3 | 0 | 204 |
| Redundant Bell state | 3 | 3 | 3 | 0 | 351 |
| Free two-qubit code | 3 | 3 | 3 | 0 | 68 |
| Empty presentation | 3 | 3 | 3 | 0 | 48 |
| **Total** | **30** | **13** | **30** | | |

The broader relation search recovered 17 positive pairs beyond fixed-site lookup. All nine negative pairs were rejected by invariant screening, with zero search nodes. Neither matcher produced a false positive, and no constructed-equivalent pair received an incorrect negative. The two forced cases returned `unresolved`: zero nodes allowed 400 preprocessing steps; zero steps allowed no charged work. No ordinary positive or negative pair exhausted its default budget.

Per-pair median times ranged approximately from 0.021 to 0.245 milliseconds for fixed-site lookup and from 0.018 to 31.977 milliseconds for unknown-permutation matching. These are local observations of unequal tasks, not a speedup claim. Reference preparation, ground-truth proof production, JSON output, and the harness's extra independent post-checks are excluded. Each routine still performs its own ordinary validation. Warm process state and allocation noise affect timings; no timing threshold is asserted by the protocol.

## Failure reporting and practical limits

Each measured pair records the finite matrices, ground truth, policies, source/runtime identity, script hash, raw results, timings, and independent checks. The forced-budget cases record the outcome of a single call. The summary counts false positives and incorrect negatives from the observed reports. A reported match contributes to recovery only after its map passes verification. The script writes the observations before returning a nonzero exit status on a failed campaign.

Controlled regression checks confirmed this behavior: a reported permutation with invalid maps retained its failed checks and counted no verified match; a matcher reporting an incorrect negative still emitted all seven rows of a reduced campaign before returning status 2. Raw campaign files remain in ignored output directories.

The favorable finite results do not establish scalable recognition, a catalog-wide novelty test, or an improvement in code discovery. The largest positive instance has 18 qubits. The current evidence supports a narrower conclusion: under explicit limits, this search can recover checked physical relations after seeded generator changes on these instances, while keeping resource refusals separate from mathematical negative decisions.
