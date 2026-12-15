# Workflow evaluations

[Documentation](../../README.md) / [Workflows](../README.md)

Use these experiments to estimate the overhead of producing and checking
evidence. A replay, an independent inspection and a fresh search can
perform very different amounts of work.

| Experiment | What it compares |
| --- | --- |
| [Small CSS programs](execution.md) | Direct computation, artifact handling, replay, inspection and rejection of a corrupted result |
| [Structured programs](structured.md) | Symbolic and expanded computations, artifact sizes and a refused expansion |
| [Generator changes](reuse.md) | Reusing a checked witness versus a fresh target analysis, including map costs |

The measurements apply to the stated fixtures and runtimes. Use the
[execution limits](../execution.md#execution-budgets) to interpret work
counters separately from timings.
