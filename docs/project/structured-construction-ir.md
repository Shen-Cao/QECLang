# Decision on a standalone construction IR and DSL

[Documentation](../README.md) / [Project](README.md)

**2026-12-22 · No-go.** QECLang will stop expanding a standalone
intermediate representation (IR) for structured code constructions.
The project will not build a general domain-specific language (DSL) for
code construction. A new surface syntax, parser, MLIR integration and
compiler-style lowering are outside the committed roadmap. The priority
is to make backend results independently checkable.

This is an engineering investment decision. The mathematical question of
when a shared representation helps remains open on the
[research roadmap](roadmap.md#questions-that-can-be-tested-with-existing-examples).
The [technology decision](../foundations/design.md#technology-decision)
also makes compiler work contingent on stable rewrite rules, target
kernels and measured bottlenecks.

## What informed the decision

In a time-boxed local experiment on 2026-12-22, we assessed the effort
to extend rank analysis from scalar cyclic generalized bicycle (GB)
codes to cyclic lifted products with rectangular matrix seeds. The
prototype reused ring-matrix operations and an
[odd-order rank calculation](../constructions/families.md#exact-analysis-before-expansion)
based on the Chinese remainder theorem (CRT). It computed both check
ranks and the logical dimension before binary expansion. On the small
cases studied, a separate reader rebuilt the binary checks and confirmed
the ranks. This calculation gives no distance guarantee.

The study compared direct GF(2) expansion and elimination, a modular
family-specific Python library and the shared IR. For the matrix case,
the library and the IR used the same CRT routine and independent reader.
Each needed only a short function to invoke the analysis and still had
to check the adjoint, block order and physical coordinates. The comparison
showed no substantial reduction in repeated checks. It also failed to
show that the IR cut engineering work on analysis, transformations or
evidence by roughly a third.

The IR added little runtime over the library when both used polynomial
gcd for scalar GB and CRT for matrix seeds. Using CRT on the scalar case
was much slower than gcd. The workloads were too small to establish a
general benefit after migration and maintenance costs. The study found
no third research task ready to use the layer.

A DNS failure prevented installation of qldpc 0.5.0 during the study.
The direct path used local binary arithmetic. Whether the upstream
group-ring, matrix and lifted-product objects can carry the required
parameters, actions and expansion maps remains unverified. The separate
[ordered CSS comparison](../analysis/catalog/qldpc_050.md) checks a
different interface.

These are historical engineering observations. The repository does not
include the prototype or run artifacts needed to reproduce the study.
The proposed layer received no formal validation.

## What stays supported

The [algebra and construction APIs](../foundations/api.md#structured-lowering)
remain available, including `GroupAlgebraElement`, `GroupAlgebraMatrix`,
`LiftedProduct`, `CyclicLiftFamily`, `ChainComplex`, sparse lowering and
the [construction and family manifests](../constructions/families.md).
QECLang retains exact rank methods, cyclic and abelian analysis, logical
witnesses, finite exclusions, canonical records and independent readers.

## Scope for backend work

Thin adapters and separately versioned
[evidence envelopes](../workflows/backend-evidence.md) let readers check
backend results against ordered inputs. A small symbolic GB node could
serve the same purpose by preserving the map from seeds to ordered checks.
This work can proceed without reopening the general IR decision.
The [`qeclang.program.v1` contract](../workflows/programs.md#program-contract)
keeps its closed operation set, canonical bytes, replay and inspection
semantics.

## When to reconsider

Reopen the decision only for a bounded study that addresses all six points.

1. Identify a third research task ready to use the same analysis or
   transformation, beyond the two cases above.
2. Show where distinct families repeat a substantial check, such as
   proving that expansion preserves the declared physical order.
3. Test the pinned upstream objects first. Prefer a thin adapter. Document
   a concrete gap, such as forced expansion or loss of the parameter
   domain, before proposing a local object model.
4. Add the new task without changing shared semantics or branching on
   family names in the core. Keep optional backend types out of core APIs.
5. Compare against a strong modular library with the same algorithm,
   inputs, budgets and backend. Show roughly a third less new engineering
   work or remove a significant duplicate correctness obligation. Report
   the absolute costs and keep runtime and memory overhead modest.
6. Maintain the [evidence standards](../analysis/evidence.md). Independently
   check row and physical column order for positive binary CSS codes,
   commutation, ranks and dimension. Verify any claimed mappings, logical
   witnesses with their duals and complete weight-layer exclusions.
   Test rejection of altered evidence. Timeouts and exhausted budgets
   leave unresolved claims unknown.

Keep the current libraries and checkers if the study falls short. Any
proposal to expand the public interface requires a separate review.

## 2026-12-27 follow-up on a symbolic frontend

One researcher on one local host completed a matched series for two
related consumers. One assigned names to logical ports across code sizes.
The other used those names to target gates between two CSS blocks.

Direct qldpc (A) served only as a reference. Specialized helpers (B)
provided a strong baseline for the thin symbolic frontend (C). All four
overhead bounds passed. For each consumer, the largest observed C value
was at most 1.25 times the smallest B value for both warm elapsed time
and a conservative proxy for peak resident memory.

The single disclosed family change enlarged a seed matrix from 1 × 2 to
2 × 3. Across both consumers, B and C each changed **8 rule sites** and
**20 nonblank, noncomment lines** (10 additions and 10 deletions). C
missed the one-third reduction target on both measures. The alternative
criterion of eliminating a duplicate rule also failed. B already used
one rule to bind original names to signed endpoint ports for both consumers.

**Keep the specialized helpers for these two consumers.** The study did
not demonstrate added value for a separate symbolic frontend on this
workload. The standalone IR and DSL decision remains **No-go**. The result
does not justify a public interface or support claims about general
productivity, hardware or multi-user performance. The checkout alone
cannot reproduce the study.
