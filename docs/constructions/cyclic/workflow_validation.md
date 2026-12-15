# Measuring cyclic proof composition

[Documentation](../../README.md) / [Constructions](../README.md) / [Cyclic quotients](README.md)

The [proof workflow](workflows.md) independently checked a distance interval of `[4,8]` for A3. The chart itself supplied `[1,16]`. The first imported proof excluded weights one through three and the second provided a weight-eight logical. The resulting lower bound leaves weights four through seven open. The [published value](validation.md) was not an input to either proof.

## Method

The experiment prepares one chart and a set of standalone proofs for each of eight constructions. Each set is used twice, first on the literal construction, then on a parent formed by multiplying each exponent by four and translating A by one and B by two. Factor admission must reproduce the expected normalized child and multiplicity. Child and parent runs use the same evidence hash.

For each published construction, the first proof checks the [low-weight layers](distance/low_weight_validation.md). The second is the lightest requested operator among the [four earlier coordinate choices](validation.md) in each sector. The importer verifies both the selected operator and its dual and can use either for the upper bound. The order-15 control uses a complete [orbit proof](distance/orbit_distance.md). A monomial seed tests the absence of logical qubits.

Both packed axis and matrix-bit budgets are zero. The script also disables physical lowering while preparing and checking the evidence. For each program it runs the interpreter, independently inspects the supplied graph and run, checks strict replay, publishes the bundle to a fresh in-memory store and checks a fresh retrieval against the expected program fingerprint. A second retrieval deliberately sets one required reader quota to zero and must fail without a claim.

## Results

| Source | Child n, k | Four-copy n, k | Child and parent distance | Reader algebra steps | Reader exclusion steps | Extra parent comparison units |
|---|---|---|---|---:|---:|---:|
| A1 | 254, 28 | 1,016, 112 | [4,82] | 5,585 | 128 | 106 |
| A2 | 126, 28 | 504, 112 | [4,20] | 2,363 | 128 | 108 |
| A3 | 48, 6 | 192, 24 | [4,8] | 1,055 | 635 | 89 |
| A4 | 46, 2 | 184, 8 | [4,12] | 1,055 | 603 | 85 |
| A5 | 180, 10 | 720, 40 | [4,57] | 3,990 | 411 | 84 |
| A6 | 900, 50 | 3,600, 200 | [4,33] | 19,672 | 411 | 88 |
| Order 15 | 30, 4 | 120, 16 | 3 | 680 | 0 | 70 |
| Monomial | 10, 0 | 40, 0 | No logicals | 80 | 0 | 27 |

The algebra and exclusion columns are the cost of one scientific inspection. Each direct and four-copy pair incurred equal charges in those columns. The parent comparison column counts the additional work on the factor relation. The order-15 reader also performed 15 orbit shifts, 7,640 transitions and 9,920 state visits in each case. The archive reader's maximum chart order was 450, including for the order-1,800 parent of A6.

The A3 direct program occupied 2,716 canonical JSON bytes and its four-copy program 3,246 bytes. The corresponding bundles occupied 14,174 and 17,651 bytes. Proof imports share the serialized chart, but each standalone verifier still checks its equations. The counts exclude the original search for witnesses, encoding time and peak process memory.

## Reproduction

```sh
mkdir -p output
PYTHONPATH=src python scripts/benchmark_cyclic_workflow.py > output/cyclic-workflow.jsonl
```

The frozen run at `e018b12` passed all eight preparations, 16 full workflows and 16 independent refusal controls on CPython 3.12.12. The script retains the raw program, run, inspection, per-stage timings, reader limits and artifact sizes. The summary checks source stability and includes all failures. Proof reuse on repeated copies establishes the same finite distance and does not show an improved asymptotic family.
