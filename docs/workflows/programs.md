# Workflow programs and operations

[Documentation](../README.md) / [Workflows](README.md)

A `qeclang.program.v1` file describes a directed acyclic graph of operations.
Each node consumes values produced by earlier nodes. The program declares
data and operations only. For example, [transport.json](../../examples/programs/transport.json)
converts a CSS code to other representations, finds a logical operator
and carries its certificate through a qubit permutation.

```sh
mkdir -p output
qeclang run examples/programs/transport.json > output/transport-run.json
qeclang run examples/programs/transport.json --replay output/transport-run.json
```

The run produces a `qeclang.run.v1` record. Replay produces a
`qeclang.replay.v1` record with a `matches` field. Exit status zero means
execution completed or replay matched. A refusal or mismatch uses exit
status two. A completed run may still contain a distance interval or a
skipped optional check. See [results, budgets and inspection](execution.md).

## Program contract

The top-level fields are `schema`, `nodes` and `outputs`. Each node has
`id`, `op`, `inputs` and `params`. Node IDs must be unique, references must
point backwards and requested outputs must exist.

Distance and witness nodes refer to a particular source node. Even if two
CSS nodes yield identical artifacts, moving evidence between them requires
an explicit relation such as an identity permutation. The executor also
checks that each certificate belongs to the exact mathematical presentation.

`Program.from_dict`, `Program.loads` and `Program.load` enforce `ProgramLimits`
on input and canonical bytes, JSON nesting and item counts, integer and string
lengths, node and dependency depth, references, fan-out and literal dimensions.
Parsing checks operation signatures and parameter shapes. It rejects unknown
operations and fields, cycles, duplicate JSON keys and nonfinite numbers.
There are no callbacks, expressions or dynamic imports. The executor checks
commutation and conversion relations when it constructs the codes.

## CSS representations

| Operation | Input → output | Parameters and meaning |
|---|---|---|
| `css.literal` | none → `css` | `code`: existing `qeclang.code.v1` CSS support lists |
| `css.chain` | `css` → `chain` | Empty parameters; `d1=Hx`, `d2=Hzᵀ` |
| `chain.css` | `chain` → `css` | Empty parameters; inverse based representation |
| `css.sparse` | `css` → `sparse_css` | Empty parameters; preserve ordered check supports |
| `sparse.css` | `sparse_css` → `css` | Empty parameters; guarded packed materialization |
| `css.permute` | `css` → `css` | `permutation`: old site `i` maps to `permutation[i]` |

## Distance and witnesses

A `distance` is a search report. To establish a `distance_claim` inspect
its premises, including any [witnesses and exclusions](distance.md).

| Operation | Input → output | Parameters and meaning |
|---|---|---|
| `css.distance` | `css` → `distance` | `sector`, `max_weight`, `max_candidates` |
| `css.witness` | `css`, `distance` → `witness` | Empty parameters; verify the supplied upper witness |
| `css.witness_distance` | `css`, `witness` → `distance_claim` | Empty parameters. A checked nontrivial logical of weight `w` establishes a finite interval `[1,w]`. |
| `css.transport` | source `css`, target `css`, `witness` → `witness` | `permutation`: verify the relationship and relabel both operator and dual |
| `css.import_witness` | `css` → `witness` | `certificate` and optional `origin`: verify a supplied certificate on this presentation |
| `css.rebase_witness` | source `css`, target `css`, `witness` → `witness` | `x_forward`, `x_reverse`, `z_forward`, `z_reverse`: check two-way generator inclusions and rebind the unchanged words |
| `css.exclude` | `css` → `exclusion` | `sector`, a positive weight `through`, and `max_steps` select a bounded exclusion or counterexample search |
| `css.exclude_sparse` | `css` → `exclusion` | The same weight and work inputs select syndrome-guided branching. Optional `permutations` propose physical symmetries for the reader to verify. |
| `css.combine_distance` | `css`, `exclusion`, `witness` → `distance_claim` | Empty parameters; combine independently verified, source-matched lower and upper premises |
| `css.full_distance` | `css`, X and Z `distance_claim` → `distance_claim` | Empty parameters; combine checked finite sector intervals using the CSS distance identity |
| `css.import_exclusion` | `css` → `exclusion` | `record`, optional `origin`; verify a supplied complete exclusion against the source |
| `css.transport_distance` | source `css`, target `css`, `distance_claim` → `distance_claim` | `relation` selects a supplied permutation or generator-space map preserving the physical metric |

## Lifts and cyclic proofs

Use [lifted-product programs](lifted.md) for symbolic ranks, expansion and
binomial certificates. The [cyclic program builder](../constructions/cyclic/workflows.md)
combines compact records using one shared chart. Every import requires
verification, even when optional relation checks are disabled.

| Operation | Input → output | Parameters and meaning |
|---|---|---|
| `lift.literal` | none → `lift` | `construction`: canonical finite abelian lifted-product seeds |
| `lift.cyclic_component` | `lift` → `lift` | `certificate` binds a scalar cyclic parent to a normalized direct summand and its multiplicity |
| `lift.parameters` | `lift` → `parameters` | `backend`, `max_steps`, `record_operations`: symbolic dimension analysis of this instance |
| `lift.import_binomial_distance` | `lift` → `structural_distance` | `certificate` supplies a reduced period-lattice basis and exact CSS parameters on a scalar finite-abelian lift with two binomial seeds. |
| `lift.import_cyclic_chart` | `lift` → `cyclic_chart` | `certificate` supplies both polynomial sector charts for one scalar cyclic lift |
| `lift.cyclic_elementary` | `lift` → `cyclic_distance_claim` | Empty parameters. Check for a monomial seed or two empty seeds. |
| `lift.cyclic_chart_distance` | `lift`, `cyclic_chart` → `cyclic_distance_claim` | Empty parameters. Use the canonical Z representative or establish zero logical dimension. |
| `lift.import_cyclic_logical` | `lift`, `cyclic_chart` → `cyclic_distance_claim` | Compact `record` for a nonzero class and its physical partner |
| `lift.import_cyclic_low_weight` | `lift`, `cyclic_chart` → `cyclic_distance_claim` | Compact `record` of exclusions through at most weight three and an upper bound |
| `lift.import_cyclic_distance` | `lift`, `cyclic_chart` → `cyclic_distance_claim` | Compact `record` of logical orbit coverage and class evidence |
| `lift.cyclic_from_binomial` | `lift`, `structural_distance` → `cyclic_distance_claim` | Empty parameters. Require a single cyclic factor. |
| `lift.cyclic_intersection` | `lift`, two `cyclic_distance_claim` → `cyclic_distance_claim` | Empty parameters. Intersect claims on this exact source. |
| `lift.cyclic_transport` | parent and child `lift`, child `cyclic_distance_claim` → `cyclic_distance_claim` | Empty parameters. Require the checked direct component edge. |
| `lift.cyclic_exclusion` | `lift`, `cyclic_distance_claim`, `css`, `exclusion` → `cyclic_distance_claim` | Empty parameters. Require a checked direct expansion and a completed imported physical exclusion. |
| `lift.cyclic_from_css` | `lift`, `cyclic_distance_claim`, `css`, `distance_claim` → `cyclic_distance_claim` | Empty parameters. Intersect with a verified interval on the direct expansion. |
| `lift.css` | `lift` → `css` | Empty parameters; explicit, guarded binary expansion |

## Memory experiments

| Operation | Input → output | Parameters and meaning |
|---|---|---|
| `css.memory_pair` | `css`, `css` → `memory_pair` | `request` selects a fixed [memory experiment](memory.md) on equal-length inputs |
| `css.import_memory_pair` | `css`, `css` → `memory_pair` | Replay a supplied `receipt` against the stated `request` on both ordered presentations |
