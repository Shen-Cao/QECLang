# Reusing checked distance intervals

[Documentation](../../README.md) / [Workflows](../README.md) / [Archives](README.md)

A checked finite distance interval can be reused when an explicit relation preserves the physical Hamming metric and the relevant CSS sector. The reuse helper reconstructs the archived interval from its actual exclusion and upper-witness evidence, then produces a new program that checks the relation to the target. It supports both bounded intervals and exact distances; equality of scalar code parameters alone is insufficient.

## API and example

```python
from qeclang.archive import InMemoryEvidenceStore, publish, make_distance_reuse_program
from qeclang.constructions import steane
from qeclang.transforms import permute_qubits
from qeclang.workflow import ExecutionLimits, Program, execute, inspect_run

source_program = Program.load("examples/programs/exact_steane.json")
source_run = execute(source_program)
store = InMemoryEvidenceStore()
key = publish(source_program, source_run, store)["bundle_id"]

permutation = [1, 2, 3, 4, 5, 6, 0]  # Old physical site i maps to permutation[i].
target = permute_qubits(steane(), permutation)
program = make_distance_reuse_program(
    store, key, "distance", target,
    {"relation": "permutation", "permutation": permutation},
)
run = execute(program, limits=ExecutionLimits(
    max_candidates=0, max_exclusion_steps=0, max_basis_bits=0,
))
inspection = inspect_run(program, run)
assert inspection["status"] == "checked"
claim = next(c for c in inspection["claims"] if c["node"] == "transported_distance")
assert claim["sector"] == "pauli" and claim["value"] == 3
```

`make_distance_reuse_program(store, key, distance_node, target, relation, *, allow_prefix=False, limits=ArchiveLimits())` accepts a packed positive `CSSCode` target. It returns a bounded data-only `Program` with outputs `target` and `transported_distance`. JSON code records must first be loaded explicitly with `qeclang.io.from_dict`.

The selected archive node must be a completed, independently checked native sector claim or a `css.full_distance` join of two such claims. Supported sector operations are `css.combine_distance` and `css.witness_distance`. The latter derives `[1,w]` from a nontrivial logical witness of weight `w`. For the example above, selecting `"x_distance"` or `"z_distance"` reuses only that sector. Selecting `"distance"` reconstructs both sector intervals and their full Pauli-distance join.

Assembly admits relation syntax, dimensions, and proof bindings. **The actual mathematical relation to the target is checked by mandatory execution or inspection of the returned program.** Successfully assembling the program does not establish that the proposed target relation is true. Setting `verify_relations=False` disables optional checks and leaves these transport obligations mandatory.

## Reconstructing the evidence

The helper calls [archive retrieval](archive.md) with the caller's current policy. This checks the stored bytes, program, completed trace, and scientific evidence afresh. It resolves the selected node's exact nominal source and premise edges. The selected distance claim and every lower/upper premise must have a matching independently checked claim whose evidence digest names the completed artifact.

The new program embeds:

1. Source and target CSS literals.
2. For each selected sector, the actual archived exclusion record through `css.import_exclusion` and actual logical certificate through `css.import_witness`.
3. The original kind of sector derivation for each reconstructed interval. `css.combine_distance` uses an exclusion and upper witness. `css.witness_distance` uses the upper witness alone. `css.full_distance` joins two selected sectors.
4. A final `css.transport_distance` edge from the checked source interval to the target.

The exclusion memberships and upper certificates stay bound to their original source presentation. They are not relabeled to claim that old generator indices describe the target. The checked relation carries the resulting interval to the target instead. This matters when generator order, dependencies, or check counts change.

`css.import_exclusion` accepts only completed `excluded` evidence and independently verifies its obligation completeness and generator identities. A producer refusal or a `found` upper witness cannot serve as a lower premise. Logical upper certificates separately establish that a finite nontrivial logical exists. See the [low-weight exclusion proof](../../analysis/distance/low_weight.md) for the distinction from a vacuous exclusion at \(k=0\).

No distance search, exclusion producer, certificate producer, elimination, or map discovery occurs in reuse. The example can run with both candidate enumeration and exclusion-production budgets set to zero. Verification still costs work: retrieval inspects the archive, execution checks the embedded premises and relation, and independent inspection checks the new run again. The helper never writes storage. Publishing the new run requires a separate explicit `publish` call.

## Supported metric relations

### Physical permutation

```json
{"relation": "permutation", "permutation": [1, 2, 3, 4, 5, 6, 0]}
```

The list is a bijection of the physical sites, mapping old site \(i\) to its listed destination. The target must equal the declared permutation of both source check matrices, retaining generator order. Permutations preserve centralizer conditions, stabilizer membership, and physical Hamming weight. The X, Z, or full Pauli interval therefore keeps its endpoints and exact/bounded status.

### Equal generator spaces

```python
relation = {
    "relation": "generator_spaces",
    "maps": {
        "x_forward": x_forward,
        "x_reverse": x_reverse,
        "z_forward": z_forward,
        "z_reverse": z_reverse,
    },
}
```

The four explicit support-index arrays certify, separately for X and Z,

\[
H^t=A H^s,\qquad H^s=B H^t.
\]

Forward rows index source generators; reverse rows index target generators. Lists must contain distinct increasing zero-based indices. The full map format and a redundant-check example appear in [upper-witness reuse](witness.md). The reader checks XOR identities without finding maps or eliminating matrices.

Equal row spaces preserve the positive CSS code on fixed physical coordinates, so both sector distances and their minimum are unchanged. The maps need not be inverse on arbitrary syndrome strings when checks are redundant. Generator weights, Tanner graphs, decoder behavior, and measurement costs may change. This relation does not certify that a new check presentation remains uniformly sparse as a family.

Both relation forms preserve sector labels. X/Z exchange, general chain maps, quasi-isomorphisms, arbitrary changes of physical basis, and circuit-performance equivalence are outside this transport contract. Physical distance preservation alone is not a fault-tolerance theorem.

### A discovered permutation and changed generators

The relation argument can also be a `qeclang.css_permutation.v1` pair report claiming `verified`, as returned by `catalog compare`. Both presentation fingerprints must match the actual archived source and requested target, in either orientation. The returned program independently checks the supplied map equations during execution and inspection. For a reverse report the helper inverts the site permutation and swaps the forward/reverse generator maps; it does not run another equivalence search.

The generated program retains `permuted_source` explicitly. One interval edge checks the physical permutation, and a second checks generator-space equality with the target. This avoids pretending that a found qubit permutation also reproduces a different ordered generator presentation. A report's status label and historical search counters are not substitutes for checking its maps.

## Scope, origins, and limits

An explicit `qeclang.css_metric_relation.v1` record can also supply the
permutation and generator maps. Its `source` and `target` fields identify
the two packed CSS presentations. For scalar cyclic seeds,
`qeclang orbit SOURCE.json TARGET.json --emit-relation` derives the maps
from the action on the two supports. Reuse binds and checks these equations
in either orientation. [Cyclic affine equivalence](../../analysis/catalog/cyclic_affine.md).

The selected source must have a supported native proof join. A raw `css.distance` report is not reusable as an independently checked interval, even when its producer labels it exact. An archive node whose interval was itself obtained by `css.transport_distance` is explicitly refused by this helper, including transported sector parents of a full join. It does not recursively reconstruct arbitrary transport ancestry. Native joins with imported exclusion and upper-witness ancestors are supported.

Lower and upper endpoints are reconstructed from the checked premises, not copied from an assurance label. An interval such as \([3,7]\) remains bounded after transport; it does not become exact. Full Pauli intervals use the minimum of the matching X/Z lower endpoints and the minimum of their upper endpoints.

Each embedded premise carries an optional `origin` hint containing the bundle key and its actual archive node. These fields are data-only, syntax-checked provenance metadata, not signatures or verification shortcuts. Executing the new program requires no archive access and checks the embedded mathematics independently of those hints. Archive hashes establish content identity, not authorship, code novelty, or equivalence classes.

`allow_prefix=True` permits extraction from an independently checked completed prefix. The selected join and all its premises must be completed; an unexecuted suffix is unavailable. Historical stop causes and reported expenditure remain unverified. The reader must opt in explicitly even if the bundle was originally published with prefix acceptance.

Retrieval uses the supplied archive JSON, program, and inspection policies. Extraction then imports the source and actual evidence under a shared bounded artifact budget; target and relation admission use the caller's dimension and JSON limits. The assembled program must fit the same program-admission policy. Execution and independent inspection have their own `max_exclusion_verify_steps` and `max_interval_transport_work` budgets. Execution also separates `max_exclusion_bits` for proof workspace from `max_basis_bits` for production. These controls apply at separate stages, not as one total allocation or wall-clock bound. A stricter current reader can refuse a previously published bundle, including because other checked portions of that bundle exceed its policy.

## Command line

Template. [Publish the source run](archive.md#command-line-archive) first.
Replace `BUNDLE_ID` and the join node, supply the actual target and the
relation for that pair. The [worked example](#cli-handoff-from-comparison-to-checked-distance)
below creates its own directory and inputs.

```sh
mkdir -p output
qeclang archive reuse-distance output/evidence.sqlite BUNDLE_ID distance \
  target.json relation.json > output/distance-reuse-program.json
qeclang run output/distance-reuse-program.json > output/distance-reuse-run.json
qeclang run output/distance-reuse-program.json --inspect output/distance-reuse-run.json
```

`target.json` uses `qeclang.code.v1` with `kind="css"`. The last file may contain an explicit relation, a pair report, or a catalog recognition result selected with `--reference-id`. The archive is opened read-only and the command prints a program, not an archive entry. Reader options include `--allow-prefix`, `--max-bundle-bytes`, `--max-reader-exclusion-steps` for low-weight evidence, and `--max-reader-steps` for symbolic rank-proof verification during archive inspection.

## CLI handoff from comparison to checked distance

This finite example starts with the existing exact Steane program. The target has independently changed X/Z generators, including zero and redundant rows, followed by a physical permutation known only to the fixture setup. None of the comparison commands receives that planted permutation.

```sh
mkdir -p output/distance-reuse-demo
qeclang catalog show steane > output/distance-reuse-demo/source.json
python - <<'PY'
import json
from pathlib import Path
from qeclang.algebra import BinaryMatrix
from qeclang.codes import CSSCode
from qeclang.io import from_dict, to_dict
from qeclang.transforms import permute_qubits
folder = Path("output/distance-reuse-demo")
source = from_dict(json.loads((folder / "source.json").read_text()))
a, b, c = source.hx.rows
changed = CSSCode(BinaryMatrix((b ^ c, a, c, a ^ b, 0), 7),
                  BinaryMatrix((c, a ^ c, a ^ b, b, 0, c), 7))
target = permute_qubits(changed, [2, 5, 1, 6, 0, 4, 3])
(folder / "target.json").write_text(json.dumps(to_dict(target)) + "\n")
PY
qeclang run examples/programs/exact_steane.json > output/distance-reuse-demo/source-run.json
qeclang archive put output/distance-reuse-demo/evidence.sqlite \
  examples/programs/exact_steane.json output/distance-reuse-demo/source-run.json \
  > output/distance-reuse-demo/receipt.json
bundle_key=$(python -c 'import json; print(json.load(open("output/distance-reuse-demo/receipt.json"))["bundle_id"])')

qeclang catalog compare output/distance-reuse-demo/source.json \
  output/distance-reuse-demo/target.json --max-nodes 1000 --max-steps 100000 \
  > output/distance-reuse-demo/pair.json
qeclang archive reuse-distance output/distance-reuse-demo/evidence.sqlite "$bundle_key" \
  distance output/distance-reuse-demo/target.json output/distance-reuse-demo/pair.json \
  > output/distance-reuse-demo/reuse.json
qeclang run output/distance-reuse-demo/reuse.json --max-candidates 0 \
  --max-exclusion-steps 0 --max-basis-bits 0 > output/distance-reuse-demo/reuse-run.json
qeclang run output/distance-reuse-demo/reuse.json \
  --inspect output/distance-reuse-demo/reuse-run.json > output/distance-reuse-demo/inspection.json
```

The reverse comparison is also accepted; no manual inversion is needed:

```sh
qeclang catalog compare output/distance-reuse-demo/target.json \
  output/distance-reuse-demo/source.json --max-nodes 1000 --max-steps 100000 \
  > output/distance-reuse-demo/reverse-pair.json
qeclang archive reuse-distance output/distance-reuse-demo/evidence.sqlite "$bundle_key" \
  distance output/distance-reuse-demo/target.json output/distance-reuse-demo/reverse-pair.json \
  > output/distance-reuse-demo/reverse-reuse.json
```

Execute and inspect `reverse-reuse.json` as above. A catalog-wide search instead produces a nested report:

```sh
qeclang catalog recognize output/distance-reuse-demo/target.json \
  --max-nodes 1000 --max-steps 100000 > output/distance-reuse-demo/recognition.json
qeclang archive reuse-distance output/distance-reuse-demo/evidence.sqlite "$bundle_key" \
  distance output/distance-reuse-demo/target.json output/distance-reuse-demo/recognition.json \
  --reference-id steane > output/distance-reuse-demo/catalog-reuse.json
qeclang run output/distance-reuse-demo/catalog-reuse.json --max-candidates 0 \
  --max-exclusion-steps 0 --max-basis-bits 0 > output/distance-reuse-demo/catalog-run.json
qeclang run output/distance-reuse-demo/catalog-reuse.json \
  --inspect output/distance-reuse-demo/catalog-run.json
```

Recognition reports both `steane` and `steane_redundant` in this example. Selecting `steane` identifies the exact reference presentation used by the archived source; the CLI checks that the nested pair is attached to the catalog query and selected reference. The maps are still rechecked against the actual source and target. A catalog ID, match label, or snapshot hash does not authorize an unrelated endpoint substitution.

### Observed handoff and separated costs

All three routes produced `completed` runs and independently `checked` target claims with `sector="pauli"` and `lower_bound=upper_bound=value=3`. Each claim was bound to the requested target presentation. Selecting `steane_redundant` instead was rejected: that pair report ends at a different ordered reference presentation from the archived source, despite representing the same underlying code.

The measured package is recoverable from commit `ea50e0f`, with source hash `6164c6b4b808533fbb346ec3a7f71a0d946501c9d3ad93220f708957cca69bd4`. The table reports medians of three fresh CLI processes per stage under CPython 3.12.12. These diagnostic latencies include Python startup/imports, input loading, computation, and JSON output to a file; they are not kernel-only timings. No speed advantage follows from their small differences.

| Relation source | Search nodes / proxy steps | Search ms | Reuse assembly ms | Execute ms | Inspect ms |
|---|---:|---:|---:|---:|---:|
| Forward pair | 12 / 2,136 | 101.6 | 105.2 | 102.4 | 102.2 |
| Reverse pair | 12 / 2,246 | 99.6 | 107.0 | 105.6 | 119.3 |
| Catalog, selecting `steane` | 24 / 4,616 | 96.8 | 109.6 | 106.3 | 102.9 |

Catalog search includes both same-width references; its counters are cumulative across them. Search used limits of 1,000 nodes and 100,000 proxy steps. Reuse assembly includes fresh archive inspection and bounded report admission. It performs no second permutation search.

Every reused execution consumed **zero** distance candidates, exclusion-production steps, and requested basis workspace. It checked two imported upper witnesses, spent 164 exclusion-verification units, and checked two metric edges totaling 301 transport-work units. Independent inspection spent 82 exclusion-verification units and the same 301 transport-work units. It reuses its own checked-premise set within the new trace; it does not trust the execution's assurance labels.

Search steps, exclusion-verification units, and transport-work units are different accounting proxies, so their numerical ratios are not speedup estimates. Their limits are also separate. The run demonstrates transfer of an already established finite bound through a discovered, checked relation; it does not improve the code, establish novelty, or replace an original distance proof. The raw commands, observations, bundle, programs, and inspections remain in ignored output storage.
