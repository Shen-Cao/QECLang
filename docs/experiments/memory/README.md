# Memory experiments

[Documentation](../../README.md) / [Experiments](../README.md)

With perfect syndromes, use the same physical errors in both arms so
that a discordant recovery identifies a difference on a specific trial.
Choose how to relate the physical coordinates before sampling.

| Inputs and goal | Protocol |
| --- | --- |
| Equivalent CSS presentations with a verified physical map | [Paired decoding](paired.md) tests a change of measured generators on BB72. |
| Two equal-length CSS codes, possibly with different logical dimensions | [Matched decoding](matched.md) shares errors by site index and checks each code with its own frame. |
| Two fixed native policies and a result to verify later | [Memory receipts](receipts.md) commit to the decisions and replay the comparison. |
| Explicit preparation, gate and measurement assumptions | [Circuit memory](circuits.md) uses a sequential CSS extraction schedule and Stim. |
| Ordered known states, measurement boundaries and single faults | [Sequential evidence](sequential_evidence.md) checks the compiled circuit and strict DEM offline. |
| Recount a fixed sample, including decoder refusals | [Statistical evidence](statistical_evidence.md) separates paired capacity trials from independent circuit shots. |
| Check placements, measurement cells and slot counts | [Static layouts](static_layouts.md) replay sequential traces on a directed line and a synthetic grid. |
| Check transport between storage, gate and imaging traps | [Zoned layouts](zoned_layouts.md) replay neutral-atom trajectories against the same logical measurements. |
| Reprice the same serial task across two architectures | [Platform comparison](platform_comparison.md) checks the Steane output distribution and reconciles extraction, availability and release. |

See [decoder assumptions](../../decoding/methods.md) for the meaning of
logical failure. The [memory workflow](../../workflows/memory.md) binds a
measurement to a code construction. The [126-qubit comparison](../order_63/decoding.md)
shows how to interpret paired intervals.
