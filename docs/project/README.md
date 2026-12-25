# Project status and development

[Documentation](../README.md)

QECLang is a binary-qubit research library. Start with the
[finite results](results.md) to see what has been demonstrated. The
[research roadmap](roadmap.md) separates open questions from those
calculations and suggests controls for new studies.

## Verification boundaries

[Ordered CSS checks](../workflows/backend-evidence.md) distinguish a backend
claim from a verified bound on a finite construction.
[Sequential circuits](../experiments/memory/sequential_evidence.md) start with
ideal initialization. [Layout comparisons](../experiments/memory/platform_comparison.md)
report structural costs. [Logical protocols](../experiments/logical/README.md)
cover fixed ideal instances with [nominal supply](../experiments/logical/magic_supply.md).
The prototype provides neither a general QEC system nor a general compiler.
It offers no hardware calibration or fault-tolerance guarantee.

## Implemented scope

| Layer | Supported work | Limit to keep in mind |
| --- | --- | --- |
| [Representations](../foundations/design.md) | Packed and sparse binary matrices, CSS codes and based chains, signed stabilizers, subsystem gauges and center sectors | General elimination can densify. A finite weight profile alone cannot prove a family is qLDPC. |
| [Structured constructions](../constructions/families.md) | Products over finite abelian groups, direct sums, family manifests, locality bounds and symbolic ranks | Explicit backend selection. Large fields and power-of-two components can still dominate. |
| [Analysis](../analysis/evidence.md) | Ranks, logical frames, erasures, distance bounds, witnesses and finite exclusions | Bounds can remain open. Numerical optimization has separate evidence. |
| [Backend evidence](../workflows/backend-evidence.md) | Independent checks on ordered positive binary CSS presentations | The exhaustive reference implementation handles at most 12 qubits. |
| [Workflows](../workflows/programs.md) | Typed programs, relation checks, replay, independent inspection and evidence archives | Transport needs a verified physical relation. Matching hashes cannot classify equivalence or novelty. |
| [Decoding](../decoding/methods.md) | Bounded, erasure and iterative decoders, perfect-syndrome simulation and structured exact examples | A syndrome match can leave a logical error. |
| [Experiments](../experiments/search/studies.md) | Seeded SQLite studies, paired memory comparisons and sequential CSS extraction with explicit faults | Circuit initialization is ideal and each run measures one basis. |
| [Dense semantics](../foundations/channels/maps.md) | Isometries, channel checks and recovery optimization with a fixed encoder and gauge preparation | Exponential storage and numerical tolerances limit these methods. |
| [Lean proofs](../../formal/README.md) | Parity, half-support exclusions, coverage cuts and minimum corrections | Translation of Python inputs to Lean literals remains outside the proofs. |

## Work on the project

The [construction IR and DSL decision](structured-construction-ir.md)
explains why QECLang stopped expanding a standalone layer and what
evidence would justify reconsidering it.

Follow the [development guide](development.md) to set up tests, maintain
documentation and keep experiments reproducible. The [report build](../../report/README.md)
and [Lean build](../../formal/README.md) have separate toolchains.
