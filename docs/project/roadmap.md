# Research roadmap

[Documentation](../README.md) / [Project](README.md)

These questions guide future experiments. See the [finite results](results.md)
for completed calculations and the [mathematical model](../foundations/research.md)
for the assumptions behind them.

## Questions that can be tested with existing examples

- **Logical decisions.** The [29-site envelope](../decoding/simplex/crossing.md#full-decision-envelope)
  covers every syndrome under independent Z flips. Which larger products
  fit the state and coefficient limits? How often do multiple roots or
  overlapping brackets prevent certification on other inputs?
- **Decoding cost.** Coverage pruning resolved 851 of 1,030
  [archived sector cutoffs](../experiments/order_63/coverage_decoding.md)
  and reduced block cutoffs in a [fresh 256-pair pilot](../experiments/order_63/coverage_pilot.md).
  Does the reduction persist at other node limits? How do latency and
  logical recovery change? Keep noise, stopping rules and paired inputs
  fixed within each comparison.
- **Construction search.** Can a structured grammar improve rate and
  distance over unconstrained matrix mutation under equal compute budgets?
  Vary seed weights and rate floors beyond the [order-63 population](../experiments/order_63/optimum.md).
  Track how often [tighter evidence](../experiments/search/refinement.md)
  changes a decision, as well as what it costs to produce and inspect.
- **Structure and lowering.** When does quotient-ring rank analysis pay
  for itself across a family? Which rewrites preserve physical weight and
  the sparse measurement presentation as well as homology? Can locality
  and dimension evidence compose across family operations? These questions
  remain open. The [construction IR decision](structured-construction-ir.md)
  explains why QECLang will not invest in a general implementation now.
- **Physical cost.** Which parameter gains survive ancilla, depth and
  connectivity constraints? The [sequential circuit model](../experiments/memory/circuits.md)
  starts from an ideal state and reads one basis. Threshold claims would
  need a specified fault-tolerant schedule, noise model and scaling study.

## Engineering decisions

Since 2026-12-25, the four logical protocols have shared an internal
[evidence runtime](../experiments/logical/evidence_runtime.md) for bounded
reads, canonical JSON, digest checks and output. Each reader still controls
admission order, work limits and mathematical verification.

For logical port assignment and gate targeting, the
[2026-12-27 follow-up](structured-construction-ir.md#2026-12-27-follow-up-on-a-symbolic-frontend)
found no maintenance advantage for a separate symbolic frontend over
specialized helpers. The standalone IR and DSL decision remains **No-go**.

## Benchmark design

| Comparison | Controls and measurements |
| --- | --- |
| Exact kernels | Repetition sectors, Steane, five-qubit, toric and Bacon–Shor fixtures. Include dependent or absent checks, zero logical dimension, invalid signs, noncommuting rows, asymmetric matrices and degenerate seeds. |
| Algebra scaling | Vary seed size and lift order. Compare against dense GF(2) on small inputs and an independent backend at larger sizes. Record construction and rank time, peak memory, expanded dimension and fill-in. |
| Distance and search | Give enumeration, optimization and candidate generation matched budgets. Retain complete intervals, verified candidates, failed runs and timeouts. Hold out family parameters for comparisons. |
| Decoder scaling | Sweep physical error probability and size at fixed noise assumptions. Verify residuals. Report block and logical failures, decoder refusals, timeouts and confidence intervals even at zero failures. |

See [development and experiment records](development.md#changes-and-experiments)
for what to retain with a run.

## Formal verification and scope

The [Lean project](../../formal/README.md) covers CSS parity witnesses,
finite weight splitting, half-support exclusions, local coverage cuts and
minimum correction proofs, including redundant equations. Python parsing,
translation and bit order still need separate validation. A proof of a
local cut does not establish coverage of an entire search tree.

Further targets include rank-certificate identities, construction rewrites
and the translation from serialized inputs to checked literals. An
asymptotic distance theorem would need explicit family hypotheses and a
separate mathematical argument.

Noncommutative actions, prime-power qudits, bosonic approximations and
dynamical codes require additional semantics. A concrete research question
should determine the next representation. Compiler or GPU work would
benefit from measured bottlenecks and stable transformation contracts.
