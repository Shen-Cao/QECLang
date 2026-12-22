# Workflows, evidence and replay

[Documentation](../README.md)

A workflow records the operations used to produce a result. Start with
the [Steane tutorial](../start/first_workflow.md) to save a run and
inspect a distance proof.

## Work with a program

| Task | Guide | Runnable program |
| --- | --- | --- |
| Write a typed graph of operations | [Program format and operation tables](programs.md) | [Relabel a logical operator](../../examples/programs/transport.json) |
| Check symbolic ranks or lower a lift | [Lifted products](lifted.md) | [Cyclic rank trace](../../examples/programs/cyclic_rank.json) |
| Combine bounds and transport evidence | [Distance claims](distance.md) | [Distance four on a torus](../../examples/programs/exact_toric_4.json) |
| Attach a decoder comparison | [Memory measurements](memory.md) | [Eight paired trials](../../examples/programs/memory_pair.json) |

## Decide what to verify

- [Backend evidence](backend-evidence.md) checks a small ordered CSS input,
  generator maps and distance bounds against a host request.
  [Steane observations and proofs](backend-evidence.md#steane-observations-and-proofs)
  shows how to inspect a scalar result with or without additional evidence.
- [External logical candidates](paired-candidates.md) checks paired logical
  operators and the ordered expansion of a small cyclic bicycle code.
- [Replay](execution.md#replay-contract) reruns a program and compares the
  full record. This requires a matching implementation and execution policy.
- [Inspection](execution.md#independent-inspection-of-saved-evidence) checks
  supported claims under the reader's own limits. Inspect a
  [completed prefix](execution.md#inspecting-a-completed-prefix) when a later step refused work.
- [Archives](archive/README.md) retain a program and run together, so a
  reader can reconstruct evidence for a new presentation.
- [Lean checkers](formal/README.md) prove specific mathematical statements
  about supplied inputs. Each guide describes the translation boundary.

See [workflow evaluations](validation/README.md) for the time, storage and
verification costs of these operations.
